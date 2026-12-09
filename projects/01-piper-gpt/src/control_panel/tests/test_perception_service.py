import unittest,pathlib,tempfile,threading,hashlib,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from perception_service import PerceptionService

class Process:
    def __init__(self):self.terminated=False
    def poll(self):return 0 if self.terminated else None
    def terminate(self):self.terminated=True
    def wait(self,**kwargs):return 0

class Tests(unittest.TestCase):
    def test_reused_sam_is_never_launched_or_terminated(self):
        service=PerceptionService({},'http://127.0.0.1:1','.',threading.Event(),health=lambda:True,spawn=lambda *a,**k:self.fail('must not launch'))
        service.open();service.close();self.assertIsNone(service.process)
    def test_user_stop_before_start_cannot_launch_service(self):
        stop=threading.Event();stop.set();service=PerceptionService({},'http://127.0.0.1:1','.',stop,spawn=lambda *a,**k:self.fail('must not launch'))
        with self.assertRaises(RuntimeError):service.open()
    def test_only_pinned_private_process_starts_and_is_reaped(self):
        with tempfile.TemporaryDirectory() as folder:
            p=pathlib.Path(folder)/'sam.py';p.write_text('# fixture, never executed');process=Process();calls=[];health=iter([False,True]);spec={'command':['python',str(p)],'cwd':folder,'file_hashes':{str(p):hashlib.sha256(p.read_bytes()).hexdigest()}}
            def spawn(command,**kwargs):calls.append(command);self.assertNotIn('GUAVA_API_KEY',kwargs['env']);return process
            service=PerceptionService(spec,'http://127.0.0.1:1',folder,threading.Event(),health=lambda:next(health),spawn=spawn)
            service.open();service.close();self.assertTrue(process.terminated);self.assertEqual(len(calls),1)
    def test_modified_start_file_cannot_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            p=pathlib.Path(folder)/'sam.py';p.write_text('modified');spec={'command':['python',str(p)],'cwd':folder,'file_hashes':{str(p):'bad'}}
            service=PerceptionService(spec,'http://127.0.0.1:1',folder,threading.Event(),health=lambda:False,spawn=lambda *a,**k:self.fail('must not launch'))
            with self.assertRaises(RuntimeError):service.open()
