"""Separate collection-mode process; all hardware/Guava imports stay in worker."""
import hashlib,json,os,pathlib,subprocess,sys,time,urllib.request,re
from base_adapter import RuntimeAdapter as PreviousAdapter
from collection_source import verify_reference

class RuntimeAdapter(PreviousAdapter):
    def readiness(self,task_id=None):
        d=self.deployment();reasons=[]
        if d.get('release_stage')!='operator_trial':reasons.append('采集版尚未配置完成。')
        try:
            from integrity import validate_deployment
            validate_deployment(d)
        except (OSError,KeyError,ValueError) as exc:reasons.append('采集版本源文件缺失或校验失败。')
        for name,digest in d.get('adapter_hashes',{}).items():
            path=pathlib.Path(__file__).parent/name
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:reasons.append('真机适配文件版本不一致：'+name)
        if not d.get('adapter_hashes'):reasons.append('缺少已配置适配版本校验。')
        allowed=d.get('allowed_tasks',[])
        if task_id and task_id not in allowed:reasons.append('此任务未配置采集协议。')
        execution_policy={}
        try:
            from execution_policy import summary
            execution_policy=summary(json.loads(pathlib.Path(d['config_path']).read_text()))
        except (OSError,KeyError,ValueError):
            if d.get('config_path'):reasons.append('执行模式配置无效。')
        return {'ready':not reasons,'reasons':reasons,'allowed_tasks':allowed,'software_checks':d.get('software_checks',{}),'stage':'operator_trial','physical_commissioned':False,'execution_policy':execution_policy,'note':'采集版软件已配置；开始时执行现场设备预检，真实任务结果尚待验证。'}
    def other_panel_idle(self):
        d=self.deployment()
        try:
            with urllib.request.urlopen(d['parallel_panel_url']+'/api/state',timeout=2) as response:state=json.load(response)
        except OSError:return
        if state.get('job',{} ) and state['job'].get('state') in ['preflight','running','stopping']:raise RuntimeError('原版本正在运行任务；请先停止它。')
        if state.get('camera',{}).get('state') in ['on','opening']:
            # Explicit new Start/Prepare may transfer an idle read-only preview.
            # The old server rechecks its job lock on this request, so a running
            # task can never be stopped or have its camera stolen here.
            base=d['parallel_panel_url']
            with urllib.request.urlopen(base+'/',timeout=2) as response:html=response.read().decode('utf8')
            token=re.search('name="csrf-token" content="([^"]+)"',html)[1]
            request=urllib.request.Request(base+'/api/camera',data=b'{"on":false}',headers={'Content-Type':'application/json','X-Guava-CSRF':token})
            with urllib.request.urlopen(request,timeout=3) as response:response.read()
            deadline=time.monotonic()+12
            while time.monotonic()<deadline:
                with urllib.request.urlopen(base+'/api/state',timeout=2) as response:state=json.load(response)
                if state.get('job') and state['job']['state'] in ['preflight','running','stopping']:raise RuntimeError('原版本已启动任务，取消新版设备交接。')
                if state.get('camera',{}).get('state')=='off':return
                time.sleep(.2)
            raise RuntimeError('原版本相机预览尚未释放，请等待关闭后重试。')
    def _launch(self,folder,extra,stop,event):
        self.other_panel_idle();d=self.deployment();cmd=[d['worker_python'],'-X','utf8','-B','-u',str(pathlib.Path(__file__).parent/'collection_worker.py'),'--deployment',str(self.path),'--output',str(folder),*extra]
        with (folder/'worker_stderr.log').open('ab') as errors:
            env=dict(os.environ,GUAVA_PANEL_OWNER_PID=str(os.getpid()))
            process=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=errors,text=True,encoding='utf8',bufsize=1,start_new_session=True,env=env)
            (folder/'process.json').write_text(json.dumps({'pid':process.pid,'started_unix':time.time(),'kind':'collection_real_worker'}))
            for line in process.stdout:
                # Stop is latched immediately by Manager; the worker checks the
                # same file before/after API and every bounded IO segment.
                if stop.is_set():self.stop();(folder/'STOP').touch()
                try:
                    row=json.loads(line)
                    if 'event' in row and row['event'] not in ['finished','error']:event(row['event'],row['data'])
                except (ValueError,TypeError):
                    with (folder/'worker_stdout.log').open('a',encoding='utf8') as f:f.write(line)
            code=process.wait();path=folder/'worker_result.json'
        if not path.is_file():raise RuntimeError('采集进程异常退出；详见本轮 worker_stderr.log。')
        result=json.loads(path.read_text())
        if code or not result.get('ok'):
            evidence=folder/'result.json'
            if evidence.is_file():
                partial=json.loads(evidence.read_text());event('execution_status',{'physical_execution':bool(partial.get('physical_execution')),'outcome':partial.get('outcome')})
            raise RuntimeError(result.get('error','采集进程失败'))
        return result['result']
    def run_task(self,task,folder,stop,event):
        ready=self.readiness(task['id'])
        if not ready['ready']:raise RuntimeError('；'.join(ready['reasons']))
        return self._launch(folder,['--task',str(folder/'task.json')],stop,event)
    def prepare_controller(self,folder):
        folder.mkdir(parents=True,exist_ok=True)
        return self._launch(folder,['--prepare-controller'],__import__('threading').Event(),lambda *a:None)
