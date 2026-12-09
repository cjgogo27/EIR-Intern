import unittest,tempfile,pathlib,sys,json,threading,time,urllib.request,urllib.error,re
P=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(P))
from manager import Manager,Conflict
from server import create_server
class Preview:
    def status(self):return {'state':'off','roles':{},'error':None}
    def close(self,**kwargs):pass
    def start(self):raise AssertionError('No automatic camera connection')
    def frame(self,role):return None
class Adapter:
    def __init__(self,ready=True):self.preview=Preview();self.ready=ready;self.starts=0;self.preparations=0;self.stops=0;self.probes=0
    def readiness(self,task_id=None):return {'ready':self.ready,'reasons':[] if self.ready else ['fixture: missing config'],'allowed_tasks':[]}
    def stop(self):self.stops+=1
    def probe(self):self.probes+=1;return {'connected':False}
    def prepare_controller(self,folder):self.preparations+=1;return {'controller':{'ctrl_mode':1,'enabled':True,'motion_status':0,'arm_status':0,'err_code':0}}
    def run_task(self,task,folder,stop,event):self.starts+=1;return {'verified_success':None,'physical_execution':False,'outcome':'fixture'}
class Tests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name);self.adapter=Adapter();self.manager=Manager(P/'catalog.json',self.root/'runs',self.adapter)
    def tearDown(self):self.tmp.cleanup()
    def test_page_polling_starts_no_camera_controller_or_task(self):
        for _ in range(3):self.manager.snapshot()
        self.assertEqual((self.adapter.starts,self.adapter.preparations,self.adapter.probes),(0,0,0));self.assertEqual(len(self.manager.catalog['tasks']),11)
    def test_start_requires_onsite_confirmation(self):
        with self.assertRaises(ValueError):self.manager.start('can_in_bin','Put can in box',False)
        self.assertEqual(self.adapter.starts,0)
    def test_explicit_start_is_the_only_way_to_launch_task(self):
        self.manager.start('can_in_bin','Put can in box',True);self.manager.thread.join(2);self.assertEqual(self.adapter.starts,1);self.assertIsNone(self.manager.job['result']['verified_success'])
    def test_controller_preparation_requires_both_actual_booleans(self):
        for args in [(False,True),(True,False),('true',True),(True,None)]:
            with self.assertRaises(ValueError):self.manager.prepare_controller(*args)
        self.assertEqual(self.adapter.preparations,0)
    def test_preparation_does_not_start_policy(self):
        self.manager.prepare_controller(True,True)
        deadline=time.monotonic()+2
        while self.manager.preparing and time.monotonic()<deadline:time.sleep(.01)
        self.assertEqual(self.adapter.preparations,1);self.assertEqual(self.adapter.starts,0);self.assertEqual(self.manager.preparation['state'],'held');self.assertIsNone(self.manager.job)
    def test_failed_readiness_never_starts_worker(self):
        self.adapter.ready=False;self.manager.start('can_in_bin','x',True);self.manager.thread.join(2);self.assertEqual(self.adapter.starts,0);self.assertEqual(self.manager.job['state'],'blocked')
    def test_model_reported_failure_is_not_waiting_for_success_review(self):
        self.adapter.run_task=lambda *a:{'terminal':'Task failed.','physical_execution':False,'verified_success':None}
        self.manager.start('can_in_bin','Put can in box',True);self.manager.thread.join(2)
        self.assertEqual(self.manager.job['state'],'failed');self.assertIn('未下发物理动作',self.manager.job['message']);self.assertEqual(self.manager.history()[0]['state'],'failed')
    def test_restart_never_resumes_stale_task(self):
        folder=self.root/'runs/20261018_000000_12345678';folder.mkdir();(folder/'status.json').write_text(json.dumps({'state':'running'}));manager=Manager(P/'catalog.json',self.root/'runs',self.adapter);self.assertIsNone(manager.thread);self.assertEqual(json.loads((folder/'status.json').read_text())['state'],'interrupted');self.assertEqual(self.adapter.starts,0)
    def test_prepare_endpoint_has_same_csrf_guard_as_task_start(self):
        server=create_server('127.0.0.1',0,self.manager);threading.Thread(target=server.serve_forever,daemon=True).start();url='http://127.0.0.1:'+str(server.server_port)
        try:
            with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(urllib.request.Request(url+'/api/prepare-controller',data=b'{"support_confirmed":true,"empty_gripper_confirmed":true}',headers={'Content-Type':'application/json'}))
            self.assertEqual(error.exception.code,403);self.assertEqual(self.adapter.preparations,0)
        finally:server.shutdown();server.server_close()
    def test_browser_policy_allows_local_preview_blob_images(self):
        server=create_server('127.0.0.1',0,self.manager);threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with urllib.request.urlopen('http://127.0.0.1:'+str(server.server_port)) as f:policy=f.headers['Content-Security-Policy']
            self.assertIn("img-src 'self' data: blob:",policy);self.assertIn("script-src 'self'",policy);self.assertIn("frame-ancestors 'none'",policy);self.assertEqual(self.adapter.starts,0)
        finally:server.shutdown();server.server_close()
if __name__=='__main__':unittest.main()
