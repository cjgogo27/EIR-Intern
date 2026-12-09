"""Local-only Guava panel. No camera, CAN, API request or worker starts at boot."""
import argparse,json,pathlib,secrets,os,zipfile,io,urllib.parse
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from manager import Manager,Conflict
from runtime_adapter import RuntimeAdapter

ROOT=pathlib.Path(__file__).resolve().parent

def create_server(host,port,manager):
    if host not in ['127.0.0.1','::1','localhost']:raise ValueError('This hardware panel must bind to loopback')
    token=secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def send(self,status,content,kind='application/json; charset=utf-8'):
            if isinstance(content,(dict,list)):content=json.dumps(content,ensure_ascii=False).encode()
            elif isinstance(content,str):content=content.encode()
            self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(content)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; object-src 'none'");self.end_headers();self.wfile.write(content)
        def do_GET(self):
            if urllib.parse.urlsplit('//'+self.headers.get('Host','')).hostname not in ['127.0.0.1','localhost','::1']:return self.send(403,{'error':'仅允许本机访问'})
            parsed=urllib.parse.urlsplit(self.path);path=parsed.path
            try:
                if path=='/':return self.send(200,(ROOT/'web/index.html').read_text(encoding='utf8').replace('__CSRF__',token),'text/html; charset=utf-8')
                if path in ['/app.js','/style.css']:
                    return self.send(200,(ROOT/'web'/path[1:]).read_bytes(),'text/javascript; charset=utf-8' if path.endswith('.js') else 'text/css; charset=utf-8')
                if path=='/api/catalog':return self.send(200,manager.catalog)
                if path=='/api/state':return self.send(200,manager.snapshot())
                if path in ['/api/frame/top','/api/frame/wrist']:
                    frame=manager.adapter.preview.frame(path.rsplit('/',1)[1])
                    return self.send(200,frame,'image/jpeg') if frame else self.send(404,{'error':'无实时画面'})
                if path=='/api/joints':
                    from joint_monitor import read as read_joints
                    return self.send(200,read_joints(str(manager.adapter.path)))
                if path.startswith('/api/runs/') and path.endswith('/download'):
                    run_id=path.split('/')[3];folder=manager.run_path(run_id);blob=io.BytesIO()
                    with zipfile.ZipFile(blob,'w',zipfile.ZIP_DEFLATED) as archive:
                        for file in folder.rglob('*'):
                            if file.is_file() and not file.is_symlink():archive.write(file,file.relative_to(folder))
                    return self.send(200,blob.getvalue(),'application/zip')
                return self.send(404,{'error':'Not found'})
            except (ValueError,OSError):return self.send(404,{'error':'Not found'})
        def do_POST(self):
            if urllib.parse.urlsplit('//'+self.headers.get('Host','')).hostname not in ['127.0.0.1','localhost','::1']:return self.send(403,{'error':'仅允许本机访问'})
            origin=self.headers.get('Origin')
            if origin and urllib.parse.urlsplit(origin).netloc!=self.headers.get('Host'):return self.send(403,{'error':'请求来源不匹配'})
            if self.headers.get('X-Guava-CSRF')!=token:return self.send(403,{'error':'请求令牌无效，请刷新页面'})
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<=size<=16384:raise ValueError('请求过大')
                data=json.loads(self.rfile.read(size) or b'{}')
                if not isinstance(data,dict):raise ValueError('请求格式无效')
                if self.path=='/api/start':return self.send(202,{'id':manager.start(data.get('task_id'),data.get('instruction'),data.get('operator_present'))})
                if self.path=='/api/stop':return self.send(200,manager.stop())
                if self.path=='/api/probe':manager.probe();return self.send(202,{'checking':True,'hardware_commands_sent':False})
                if self.path=='/api/prepare-controller':manager.prepare_controller(data.get('support_confirmed'),data.get('empty_gripper_confirmed'));return self.send(202,{'preparing':True,'task_started':False})
                if self.path=='/api/camera':manager.cameras(data.get('on') is True);return self.send(202,{'requested':True,'hardware_commands_sent':False})
                return self.send(404,{'error':'Not found'})
            except Conflict as exc:return self.send(409,{'error':str(exc)})
            except (ValueError,TypeError) as exc:return self.send(400,{'error':str(exc)})
            except Exception:return self.send(500,{'error':'操作失败，未启动新的动作。请查看服务日志。'})
    return ThreadingHTTPServer((host,port),Handler)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=18733);parser.add_argument('--deployment',required=True);parser.add_argument('--runs',required=True);args=parser.parse_args()
    manager=Manager(ROOT/'catalog.json',args.runs,RuntimeAdapter(args.deployment));server=create_server(args.host,args.port,manager)
    print(json.dumps({'url':f'http://{args.host}:{server.server_port}/','automatic_start':False,'hardware_connections_on_startup':False,'api_requests_on_startup':False}),flush=True)
    try:server.serve_forever(poll_interval=.2)
    finally:manager.stop();server.server_close()
if __name__=='__main__':main()
