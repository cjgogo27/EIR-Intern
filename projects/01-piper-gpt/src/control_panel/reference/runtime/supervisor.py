"""Detached process supervisor; retains credential in memory, never on disk."""
import fcntl,json,os,pathlib,subprocess,sys,time
spec=json.load(sys.stdin);job=pathlib.Path(spec['job_dir']);dest=pathlib.Path(spec['dest'])
lock=(job/'supervisor.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
restart=0
while True:
 with (job/'manager.stdout.log').open('ab') as out,(job/'manager.stderr.log').open('ab') as err:
  p=subprocess.Popen([spec['python'],'-B','-u',str(job/'manager.py')],cwd=spec['root'],env=os.environ.copy(),stdin=subprocess.PIPE,stdout=out,stderr=err)
  p.stdin.write(json.dumps(spec).encode());p.stdin.close()
  (job/'supervisor_status.json').write_text(json.dumps({'pid':os.getpid(),'manager_pid':p.pid,'restart_count':restart,'at_unix':time.time()}))
  while p.poll() is None:
   try:age=time.time()-(dest/'progress.json').stat().st_mtime
   except OSError:age=0
   if age>180:
    p.terminate()
    try:p.wait(timeout=15)
    except subprocess.TimeoutExpired:p.kill()
    break
   time.sleep(10)
  code=p.wait()
 with (job/'supervisor_events.jsonl').open('a') as f:f.write(json.dumps({'at_unix':time.time(),'manager_exit':code,'restart_count':restart})+'\n')
 if code==0 and ((dest/'STOP_AFTER_CURRENT').exists() or (dest/'COLLECTION_COMPLETE.json').exists()):break
 restart+=1;time.sleep(min(60,5*restart))
