import pathlib,json,threading,time,uuid,copy,re
class Cancelled(RuntimeError):pass

class Conflict(RuntimeError):pass
def reported_failure(result):
    return str(result.get('terminal','')).strip().lower()=='task failed.'
class Manager:
    def __init__(self,catalog,output,adapter):
        self.catalog=json.loads(pathlib.Path(catalog).read_text(encoding='utf8'));self.output=pathlib.Path(output);self.output.mkdir(parents=True,exist_ok=True);self.adapter=adapter;self.lock=threading.RLock();self.job=None;self.thread=None;self.stop_event=None;self.probe_state={'connected':None,'message':'尚未连接，页面不会自动探测或使能设备。'};self.probing=False;self.preparing=False;self.preparation={'state':'idle','message':'若机械臂未处于 CAN 控制，可使用设备准备；需要现场可靠支撑空爪机械臂。'}
        # Recover audit history only. Never resume a job or connect hardware.
        for p in self.output.glob('*/status.json'):
            try:
                data=json.loads(p.read_text(encoding='utf8'))
                if data.get('state') in ['preflight','running','stopping']:
                    data.update(state='interrupted',message='界面服务曾重启；该任务不会自动续跑。',ended_unix=time.time());p.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
            except (OSError,ValueError):pass
    def _save(self):
        if not self.job:return
        path=self.output/self.job['id']/'status.json';tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(self.job,ensure_ascii=False,indent=2),encoding='utf8');tmp.replace(path)
    def event(self,kind,data):
        with self.lock:
            row={'type':kind,'at_unix':time.time(),**data};self.job['events'].append(row)
            if len(self.job['events'])>300:self.job['events']=self.job['events'][-300:]
            with (self.output/self.job['id']/'events.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
            if kind=='tool_start':self.job['current_tool']=data['name']
            if kind in ['tool_result','tool_error']:
                self.job['actions']+=1;self.job['current_tool']=None;self.job['physical_execution']=self.job.get('physical_execution',False) or data.get('physical_execution',False)
            if kind=='execution_status':self.job['physical_execution']=self.job.get('physical_execution',False) or data.get('physical_execution',False)
            self._save()
    def snapshot(self):
        with self.lock:
            return {'job':copy.deepcopy(self.job),'connection':copy.deepcopy(self.probe_state),'probing':self.probing,'preparing':self.preparing,'preparation':copy.deepcopy(self.preparation),'readiness':self.adapter.readiness(),'task_readiness':{task['id']:self.adapter.readiness(task['id']) for task in self.catalog['tasks']},'camera':self.adapter.preview.status(),'automatic_start':False,'api':{'endpoint':'https://www.juapi.net/v1','model':'gpt-6-astra','configured':bool(__import__('os').environ.get('GUAVA_API_KEY'))},'runs':self.history()}
    def history(self):
        values=[]
        for path in sorted(self.output.glob('*/status.json'),reverse=True)[:30]:
            try:
                s=json.loads(path.read_text(encoding='utf8'))
                if reported_failure(s.get('result',{})):s.update(state='failed',message='GPT 报告任务失败；请查看工具拒绝原因。')
                values.append({k:s.get(k) for k in ['id','task_id','task_name','state','started_unix','ended_unix','actions','message']})
            except (ValueError,OSError):pass
        return values
    def start(self,task_id,instruction,present):
        if present is not True:raise ValueError('请先确认现场看护已就位。')
        matches=[x for x in self.catalog['tasks'] if x['id']==task_id]
        if len(matches)!=1:raise ValueError('未知任务')
        if not isinstance(instruction,str) or not 1<=len(instruction.strip())<=3000:raise ValueError('任务指令长度必须为1–3000字符。')
        with self.lock:
            if self.preparing or self.probing:raise Conflict('设备准备或检查进行中；暂不能开始任务。')
            if self.thread and self.thread.is_alive():raise Conflict('已有任务运行中，请先停止。')
            task=copy.deepcopy(matches[0]);task['instruction']=instruction.strip();run_id=time.strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8];folder=self.output/run_id;folder.mkdir()
            self.stop_event=threading.Event();self.job={'id':run_id,'task_id':task_id,'task_name':task['name'],'instruction':task['instruction'],'state':'preflight','started_unix':time.time(),'actions':0,'events':[],'current_tool':None,'verified_success':None,'decision_source':'gpt_api','message':'检查设备与工具后端；尚未下发动作。'};self._save()
            (folder/'task.json').write_text(json.dumps(task,ensure_ascii=False,indent=2),encoding='utf8')
            self.thread=threading.Thread(target=self._worker,args=(task,folder,self.stop_event),daemon=True);self.thread.start();return run_id
    def _worker(self,task,folder,stop):
        try:
            self.event('preflight',{'message':'启动来自用户界面点击；无自动回位、自动示教或预设任务动作。'})
            ready=self.adapter.readiness(task['id'])
            if not ready['ready']:
                with self.lock:self.job.update(state='blocked',message='；'.join(ready['reasons']))
                self.event('blocked',{'reasons':ready['reasons']});return
            self.adapter.preview.close(wait=True)
            if stop.is_set():raise Cancelled('用户已停止任务')
            with self.lock:self.job.update(state='running',message='采集版启动检查；通过后由 GPT API 按原采集协议选择工具。')
            result=self.adapter.run_task(task,folder,stop,self.event)
            failed=reported_failure(result)
            with self.lock:self.job.update(state='stopped' if stop.is_set() else 'failed' if failed else 'finished',message='任务已停止，不会自动续跑。' if stop.is_set() else ('GPT 报告任务失败；'+('本轮未下发物理动作。' if not result.get('physical_execution') else '已保存执行记录。')) if failed else '采集版循环结束；模型结束声明与真实成功复核分开记录。',result=result)
        except Cancelled:
            with self.lock:self.job.update(state='stopped',message='任务已停止，不会自动续跑。')
        except Exception as exc:
            with self.lock:self.job.update(state='stopped' if stop.is_set() else 'failed',message=str(exc),error_type=type(exc).__name__)
            self.event('error',{'message':str(exc),'error_type':type(exc).__name__})
        finally:
            with self.lock:self.job['ended_unix']=time.time();self.job['current_tool']=None;self._save()
    def stop(self):
        with self.lock:
            self.adapter.stop()
            self.adapter.preview.close()
            if self.stop_event:self.stop_event.set()
            if self.preparing and getattr(self,'preparation_folder',None):(self.preparation_folder/'STOP').touch()
            if self.job and self.job['state'] in ['preflight','running','stopping']:
                (self.output/self.job['id']/'STOP').write_text('User clicked Stop; no further tools may be dispatched.\n')
                self.job.update(state='stopping',message='已停止后续工具；当前有限动作结束后退出。现场急停仍使用机械臂硬件按钮。');self._save()
            return {'stopped':True,'automatic_restart':False}
    def probe(self):
        with self.lock:
            if self.preparing:raise Conflict('设备准备中，请等待状态返回。')
            if self.probing:return
            if self.thread and self.thread.is_alive():raise Conflict('任务运行时不另建控制连接。')
            self.probing=True
        def worker():
            try:value=self.adapter.probe()
            except Exception:value={'connected':False,'message':'设备不可用。'}
            with self.lock:self.probe_state={**value,'checked_unix':time.time()};self.probing=False
        threading.Thread(target=worker,daemon=True).start()
    def cameras(self,on):
        with self.lock:
            if self.preparing:raise Conflict('设备准备中，请等待状态返回。')
            if self.thread and self.thread.is_alive():raise Conflict('任务运行时由任务记录器使用相机。')
            if on:self.adapter.preview.start()
            else:self.adapter.preview.close()
    def prepare_controller(self,supported,empty):
        if supported is not True or empty is not True:raise ValueError('设备准备必须先确认空爪且已有现场可靠支撑。')
        with self.lock:
            if self.preparing or self.probing or self.thread and self.thread.is_alive():raise Conflict('设备或任务正在使用中。')
            self.preparing=True;self.preparation={'state':'preparing','message':'正在核查姿态并交还 CAN；请保持支撑，未确认前不要松手。'}
        def worker():
            try:
                self.adapter.preview.close(wait=True);folder=self.output.parent/'controller_preparation'/time.strftime('%Y%m%d_%H%M%S');folder.mkdir(parents=True,exist_ok=True);self.preparation_folder=folder;result=self.adapter.prepare_controller(folder)
                with self.lock:
                    self.preparation={'state':'held','message':'已确认 CAN 保持当前姿态且控制器真实到位。缓慢卸去支撑，确认不下沉后退开，再勾选现场看护并开始任务。','result':result}
                    robot=result.get('controller',{})
                    if robot:self.probe_state={'connected':True,'control_ready':bool(robot.get('enabled') and robot.get('ctrl_mode')==1 and robot.get('motion_status')==0 and robot.get('arm_status')==0 and robot.get('err_code')==0),'robot':robot,'message':'设备准备已完成，已读取当前保持和到位状态。','checked_unix':time.time()}
            except Exception as exc:
                with self.lock:self.preparation={'state':'failed','message':str(exc)+' 请保持可靠支撑；此操作没有开始任务。'}
            finally:
                with self.lock:self.preparing=False
        threading.Thread(target=worker,daemon=True).start()
    def run_path(self,run_id):
        if not re.fullmatch(r'\d{8}_\d{6}_[0-9a-f]{8}',run_id):raise ValueError('Invalid run identifier')
        path=(self.output/run_id).resolve()
        if not path.is_relative_to(self.output.resolve()) or not path.is_dir():raise ValueError('Run not found')
        return path
