import unittest,tempfile,pathlib,sys,types
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from connection_probe import inspect

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name);self.can=self.root/'can_follower';self.can.mkdir();(self.can/'type').write_text('280');(self.can/'flags').write_text('0x41');self.names=[];self.closed=False
    def tearDown(self):self.tmp.cleanup()
    def factory(self,name):
        self.names.append(name)
        state=dict(enabled=True,ctrl_mode=1,arm_status=0,err_code=0,motion_status=0)
        def close():self.closed=True
        return types.SimpleNamespace(connect=lambda **kw:None,read_state=lambda **kw:types.SimpleNamespace(as_dict=lambda:state),_sdk=types.SimpleNamespace(DisconnectPort=close))
    def test_renamed_interface_is_used_and_feedback_connection_is_closed(self):
        result=inspect({'can_interface':'can_follower'},self.factory,self.root)
        self.assertTrue(result['connected']);self.assertTrue(result['control_ready']);self.assertEqual(self.names,['can_follower']);self.assertTrue(self.closed);self.assertFalse(result['hardware_commands_sent'])
    def test_missing_interface_is_not_reported_as_disconnected_power(self):
        result=inspect({'can_interface':'can0'},self.factory,self.root)
        self.assertEqual(result['error_code'],'interface_missing');self.assertEqual(self.names,[])
    def test_down_or_non_can_interface_never_opens_sdk(self):
        for filename,value,code in [('flags','0x40','interface_down'),('type','1','not_can')]:
            (self.can/filename).write_text(value);result=inspect({'can_interface':'can_follower'},self.factory,self.root);self.assertEqual(result['error_code'],code)
        self.assertEqual(self.names,[])

if __name__=='__main__':unittest.main()
