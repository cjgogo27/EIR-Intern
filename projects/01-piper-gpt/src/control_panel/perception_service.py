"""SAM lifecycle, entered only by an explicit UI task start after CAN gates."""
import json,os,pathlib,subprocess,time,urllib.request,urllib.parse,hashlib

class PerceptionService:
    def __init__(self,spec,url,output,stop,health=None,spawn=None):
        self.spec=spec or {};self.url=url.rstrip('/');self.output=pathlib.Path(output);self.stop=stop;self.process=None;self.log=None;self.health=health or self._health;self.spawn=spawn or subprocess.Popen
    def _health(self):
        try:
            with urllib.request.urlopen(self.url+'/health',timeout=1) as response:return json.load(response).get('status')=='ok'
        except (OSError,ValueError):return False
    def open(self):
        if self.stop.is_set():raise RuntimeError('用户已停止任务')
        if urllib.parse.urlparse(self.url).hostname not in ['127.0.0.1','localhost','::1']:raise RuntimeError('本站 SAM 必须使用本机服务。')
        if self.health():return
        command=self.spec.get('command');pins=self.spec.get('file_hashes',{})
        if not command or not pins:raise RuntimeError('SAM 服务未启动，且未配置本站专用启动方式。')
        for name,expected in pins.items():
            if hashlib.sha256(pathlib.Path(name).read_bytes()).hexdigest()!=expected:raise RuntimeError('SAM 启动文件版本发生变化。')
        env=dict(os.environ,**self.spec.get('environment',{}));env.pop('GUAVA_API_KEY',None)
        self.log=(self.output/'sam_service.log').open('ab')
        self.process=self.spawn(command,cwd=self.spec['cwd'],env=env,stdin=subprocess.DEVNULL,stdout=self.log,stderr=subprocess.STDOUT,start_new_session=True)
        deadline=time.monotonic()+self.spec.get('startup_timeout_s',90)
        while time.monotonic()<deadline:
            if self.stop.is_set():raise RuntimeError('用户已停止任务')
            if self.process.poll() is not None:raise RuntimeError('SAM 服务启动失败；详见本轮 sam_service.log。')
            if self.health():return
            self.stop.wait(.25)
        raise RuntimeError('SAM 服务启动超时；未执行机械臂动作。')
    def close(self):
        try:
            # Never stop a pre-existing/shared server. Only reap our own child.
            if self.process and self.process.poll() is None:
                self.process.terminate()
                try:self.process.wait(timeout=8)
                except subprocess.TimeoutExpired:self.process.kill();self.process.wait(timeout=3)
        finally:
            if self.log:self.log.close()
