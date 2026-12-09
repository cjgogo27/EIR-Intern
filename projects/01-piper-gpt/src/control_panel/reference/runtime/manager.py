"""Sixteen-slot per-task quota dispatcher. Secrets are received only via stdin."""
import datetime, fcntl, hashlib, json, os, pathlib, signal, shutil, subprocess, sys, time, urllib.request

def atomic(path,value):
 tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(value,indent=2));tmp.replace(path)
def read(path,default=None):
 try:return json.loads(path.read_text())
 except (OSError,ValueError):return default

def identity(pid):
 try:
  p=pathlib.Path('/proc')/str(pid);stat=(p/'stat').read_text().split()
  if stat[2]=='Z':return None
  return stat[21]
 except (OSError,IndexError):return None

def alive(row):
 return bool(row.get('pid') and row.get('process_start') and identity(row['pid'])==row['process_start'])

def capacity_available(active,external,limit):
 return len(active)+len(external)<limit

def stats(entries,tasks):
 result={t:{k:{'attempts':0,'finished':0,'original_success':0,'native_complete':0,'prechecked':0,'filtered_qualified':0} for k in ['base','branch']} for t in tasks}
 for e in entries:
  c=result[e['task']][e['kind']];c['attempts']+=1;r=e.get('result')
  if r is not None:
   c['finished']+=1;c['original_success']+=bool(r.get('original_success'));c['native_complete']+=bool(r.get('terminal_complete') and r.get('native_path'))
   c['prechecked']+=bool(r.get('automated_audit',{}).get('collection_precheck_passed')) and e.get('review',{}).get('outcome')!='rejected'
   c['filtered_qualified']+=e.get('review',{}).get('outcome')=='approved'
 return result


def carried_entries(directories):
 entries=[]
 for directory in directories:
  parent=pathlib.Path(directory)
  for e in read(parent/'ledger.json',[]):
   if not e.get('result'):continue
   review=read(parent/'reviews'/f"{e['id']:07d}.json")
   if review:
    audit=e['result'].get('automated_audit',{})
    valid=review.get('raw_sha256')==audit.get('raw_sha256') and review.get('outcome') in ('approved','rejected')
    if review.get('outcome')=='approved':valid=valid and all(review.get(k) is True for k in ('native_pass','physical_pass','visual_pass','rationale_pass'))
    if valid:e['review']=review
   entries.append(e)
 return entries

def main():
 spec=json.load(sys.stdin);key=spec.pop('api_key');dest=pathlib.Path(spec['dest']);job=pathlib.Path(spec['job_dir']);root=pathlib.Path(spec['root'])
 lock=(job/'manager.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 inventory_file=pathlib.Path(spec['inventory_path']);assert hashlib.sha256(inventory_file.read_bytes()).hexdigest()==spec['inventory_sha256'];inventory=read(inventory_file);from quota import choose,occupancy
 entries=read(dest/'ledger.json',[]);children={};cooldown=0;last_launch=0;last_resource=0;last_freeze=0;usage={};frozen_ok=True;sam_ok=False;sam_failures=0;last_sam_restart=0;last_transport_signature=None
 def event(event_name,**kwargs):
  with (dest/'events.jsonl').open('a') as f:f.write(json.dumps({'at_unix':time.time(),'event':event_name,**kwargs})+'\n')
 def save():atomic(dest/'ledger.json',entries)
 def source_ok():
  for base,filename in [(root,'candidate_freeze.json'),(job,'job_freeze.json')]:
   for name,h in read(job/filename,{}).items():
    p=base/name
    if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=h:return False
  return True
 def update_resources():
  nonlocal sam_ok,sam_failures
  try:
   p=subprocess.run(['nvidia-smi','--query-gpu=memory.free,memory.used,utilization.gpu','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=10)
   gpu=[float(x.strip()) for x in p.stdout.splitlines()[0].split(',')] if p.returncode==0 else [0,0,0]
   ok=p.returncode==0
  except Exception:gpu=[0,0,0];ok=False
  mem=int(next(x.split()[1] for x in pathlib.Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))/1024**2
  try:
   with urllib.request.urlopen('http://127.0.0.1:8114/health',timeout=5) as r:sam_ok=r.status==200
  except Exception:sam_ok=False
  sam_failures=0 if sam_ok else sam_failures+1
  sample={'at_unix':time.time(),'gpu_query_ok':ok,'gpu_free_mib':gpu[0],'gpu_used_mib':gpu[1],'gpu_utilization':gpu[2],'mem_available_gib':mem,'disk_free_gib':shutil.disk_usage(dest).free/1024**3,'sam3_healthy':sam_ok}
  with (dest/'resources.jsonl').open('a') as f:f.write(json.dumps(sample)+'\n')
  return sample
 def recover_sam():
  nonlocal last_sam_restart
  service='/home/eir/cjfrank/piper_staged/20261013_v1/evidence/sam3_isolated_v2/sam3_server.py'
  owned=[]
  for d in pathlib.Path('/proc').iterdir():
   if not d.name.isdigit():continue
   try:argv=(d/'cmdline').read_bytes().decode().split('\0')
   except OSError:continue
   if service in argv and '--port' in argv and argv[argv.index('--port')+1]=='8114':owned.append((int(d.name),identity(int(d.name))))
  for pid,start in owned:
   if identity(pid)==start:os.kill(pid,signal.SIGTERM)
  if owned:time.sleep(3)
  for pid,start in owned:
   if identity(pid)==start:os.kill(pid,signal.SIGKILL)
  log=(job/'sam3_recovery.log').open('ab')
  p=subprocess.Popen([spec['sam_python'],'-B','-u',service,'--host','127.0.0.1','--port','8114','--device','cuda'],cwd=root,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,env=os.environ.copy());log.close();last_sam_restart=time.time();event('restart_project_sam3',pid=p.pid)
 event('manager_started',pid=os.getpid(),resuming_entries=len(entries))
 while True:
  now=time.time();changed=False
  # Recover dispatched children using their immutable PID/start-time binding.
  for e in entries:
   if e.get('result') is not None:continue
   ep=pathlib.Path(e['output']);started=read(ep/'started.json',{})
   if not e.get('process_start') and started.get('pid'):
    e.update(pid=started['pid'],process_start=started.get('process_start'));changed=True
   p=children.get(e['id'])
   if p is not None:p.poll()
   if alive(e):
    activity=read(ep/'activity.json',{});activity_time=activity.get('at_unix',e['dispatched_at'])
    stale=now-activity_time>spec['inactivity_timeout_seconds'] or now-e['dispatched_at']>spec['worker_timeout_seconds']
    if stale and not e.get('interrupt_at'):
     os.kill(e['pid'],signal.SIGINT);e['interrupt_at']=now;changed=True;event('worker_timeout_interrupt',id=e['id'],pid=e['pid'])
    elif e.get('interrupt_at') and now-e['interrupt_at']>30:
     os.kill(e['pid'],signal.SIGKILL);event('worker_timeout_kill',id=e['id'],pid=e['pid'])
    continue
   # Tiny reservation/spawn gap is never retried with the same seed.
   if now-e['dispatched_at']<20:continue
   row=read(ep/'result.json')
   if row is None:
    ep.mkdir(parents=True,exist_ok=True);row={'status':'interrupted_or_worker_exit','task':e['task'],'kind':e['kind'],'seed':e['seed'],'index':e['index'],'original_success':False,'training_eligible':False,'incomplete':True,'finished_at_unix':now};atomic(ep/'result.json',row)
   e['result']=row;changed=True;event('episode_finished',id=e['id'],task=e['task'],kind=e['kind'],status=row.get('status'),original_success=row.get('original_success',False),prechecked=row.get('automated_audit',{}).get('collection_precheck_passed',False))
   children.pop(e['id'],None)
   if row.get('error_type') in ['ConnectionError','Timeout','HTTPError']:cooldown=max(cooldown,now+60)
  for e in entries:
   if not e.get('result'):continue
   review=read(dest/'reviews'/f"{e['id']:07d}.json")
   if review and review!=e.get('review'):
    a=e['result'].get('automated_audit',{});valid=review.get('raw_sha256')==a.get('raw_sha256') and review.get('outcome') in ['approved','rejected']
    if review.get('outcome')=='approved':valid=valid and all(review.get(k) is True for k in ['native_pass','physical_pass','visual_pass','rationale_pass'])
    if valid:e['review']=review;changed=True
  if changed:save()
  active=[e for e in entries if e.get('result') is None and (alive(e) or now-e['dispatched_at']<20)]
  external=[]
  predecessors=spec.get('draining_predecessors',[spec['draining_predecessor']] if spec.get('draining_predecessor') else [])
  seen_processes=set()
  for previous_dir in predecessors:
   for e in read(pathlib.Path(previous_dir)/'ledger.json',[]):
    key_id=(e.get('pid'),e.get('process_start'))
    if alive(e) and key_id not in seen_processes:
     external.append(e);seen_processes.add(key_id)
  counts=stats(entries,spec['tasks'])
  quota_counts=stats(entries+carried_entries(spec.get('carry_campaigns',[])),spec['tasks'])
  if now-last_resource>=30:usage=update_resources();last_resource=now
  if now-last_freeze>=120:frozen_ok=source_ok();last_freeze=now
  if not sam_ok and sam_failures>=3 and not active and not external and usage.get('gpu_query_ok') and now-last_sam_restart>300:
   try:recover_sam();cooldown=max(cooldown,time.time()+45)
   except Exception as exc:event('sam3_recovery_failed',error_type=type(exc).__name__);last_sam_restart=time.time()
  drain=(dest/'STOP_AFTER_CURRENT').exists()
  reasons=[]
  if drain:reasons.append('user_drain')
  if not frozen_ok:reasons.append('source_changed_requires_new_revision')
  if not usage.get('gpu_query_ok'):reasons.append('GPU_driver_unavailable')
  if usage.get('gpu_free_mib',0)<spec['min_gpu_free_mib']:reasons.append('GPU_memory_low')
  if usage.get('mem_available_gib',0)<spec['min_mem_available_gib']:reasons.append('RAM_low')
  if usage.get('disk_free_gib',0)<spec['min_disk_free_gib']:reasons.append('disk_low_all_records_preserved')
  if not sam_ok:reasons.append('SAM3_unavailable')
  if now<cooldown:reasons.append('recovery_backoff')
  # Repeated transport/auth failures are global backoff conditions, never task failures.
  last=sorted([e for e in entries if e.get('result')],key=lambda e:e['result'].get('finished_at_unix',0))[-8:]
  if len(last)>=4:
   bad=0
   for e in last[-4:]:
    try:lines=(pathlib.Path(e['output'])/'http_attempts.jsonl').read_text().splitlines();tail=[json.loads(x) for x in lines[-3:]]
    except (OSError,ValueError):tail=[]
    if tail and all(x.get('status')!=200 for x in tail):bad+=1
   signature=tuple(e['id'] for e in last[-4:])
   if bad==4 and now>cooldown and signature!=last_transport_signature:
    last_transport_signature=signature;cooldown=now+300;reasons.append('consecutive_transport_failures_backoff');event('transport_backoff',seconds=300)
  # Immutable inventory predates v1; carry its live ledger for successes, reservations, parents and consumed pairs.
  scheduling_entries=entries+carried_entries(spec.get('quota_carry_campaigns',[]))
  # Include in-flight predecessor reservations as carried_entries intentionally selects finished rows only.
  for directory in spec.get('quota_carry_campaigns',[]):
   scheduling_entries += [e for e in read(pathlib.Path(directory)/'ledger.json',[]) if not e.get('result')]
  next_job=choose(spec,inventory,scheduling_entries)
  quota_status=occupancy(spec,inventory,scheduling_entries)
  if not reasons and next_job and capacity_available(active,external,spec['workers']) and now-last_launch>=3:
   seq=max([e['id'] for e in entries],default=-1)+1
   slot=next(s for s in range(spec['workers']) if s not in {e['slot'] for e in active})
   e={**next_job,'id':seq,'index':seq,'seed':spec['seed_start']+seq,'slot':slot,'output':str(dest/'episodes'/f'{seq:07d}_{next_job["kind"]}_{next_job["task"]}'),'dispatched_at':now}
   assert not pathlib.Path(e['output']).exists();entries.append(e);save()
   logdir=dest/'worker_logs';logdir.mkdir(exist_ok=True)
   with (logdir/f'{seq:07d}.stdout.log').open('xb') as out,(logdir/f'{seq:07d}.stderr.log').open('xb') as err:
    payload={**e,'campaign':spec['campaign'],'api_key':key,'api_base_url':spec['api_base_url'],'phase':'seven_official16','concurrency_limit':spec['workers']}
    p=subprocess.Popen([spec['python'],'-B','-u',str(job/'worker.py')],cwd=root,env=os.environ.copy(),stdin=subprocess.PIPE,stdout=out,stderr=err,start_new_session=True)
    e.update(pid=p.pid,process_start=identity(p.pid));save();p.stdin.write(json.dumps(payload).encode());p.stdin.close();children[e['id']]=p
   event('dispatched',**{k:v for k,v in e.items() if k!='result'});active.append(e);last_launch=now
  state='draining' if drain else ('waiting_for_valid_branch_parents' if next_job is None and not active else ('waiting_for_resources_or_recovery' if reasons else 'collecting'))
  progress={'at_unix':time.time(),'campaign':spec['campaign'],'state':state,'manager_pid':os.getpid(),'draining_predecessor_active':len(external),'total_active_including_predecessor':len(active)+len(external),'workers_limit':spec['workers'],'active':[{k:e.get(k) for k in ['id','pid','slot','task','kind','seed','output']} for e in active],'counts':stats(entries,spec['tasks']),'cumulative_counts':quota_counts,'carry_campaigns':spec.get('carry_campaigns',[]),'resources':usage,'wait_reasons':reasons,'training_ready':False,'collected_quota_count':sum(min(c['collected'],c['target']) for v in quota_status.values() for c in v.values()),'quota_status':quota_status,'missing_environment_tasks':[t for t in spec['tasks'] if t not in spec['supported_tasks']],'review_note':'prechecked != filtered qualified; physical/visual and rationale review pending','targets':{'base':spec['base_targets'],'branch':spec['branch_targets']}}
  atomic(dest/'progress.json',progress)
  if not active and all(c['remaining_collected']==0 for v in quota_status.values() for c in v.values()):
   progress['state']='collection_complete';atomic(dest/'progress.json',progress);atomic(dest/'COLLECTION_COMPLETE.json',progress);event('collection_complete');return
  if drain and not active:event('drain_complete');return
  time.sleep(2)

if __name__=='__main__':main()
