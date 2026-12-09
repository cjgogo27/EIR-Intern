import unittest,subprocess,sys,pathlib,json,tempfile,types,threading
P=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(P))
class Tests(unittest.TestCase):
    def scenario(self,task,mode='protocol'):
        result=subprocess.run([sys.executable,'-X','utf8','-B',str(P/'tests/scenario.py'),task,mode],capture_output=True,text=True,encoding='utf8',timeout=45)
        self.assertEqual(result.returncode,0,result.stderr+'\n'+result.stdout);return json.loads(result.stdout.splitlines()[-1])
    def test_all_eleven_task_protocols_load_without_mujoco_hardware_or_api(self):
        for task in json.loads((P/'catalog.json').read_text())['tasks']:
            with self.subTest(task=task['id']):
                result=self.scenario(task['id']);self.assertEqual(result['tool_calls'],0);self.assertEqual(result['max_tokens'],2048)
    def test_actual_successful_17_action_trace_recovers_from_two_tool_errors(self):
        result=self.scenario('arrange_by_size','recovery');self.assertEqual(result['tool_calls'],17);self.assertEqual(result['api_calls'],18);self.assertTrue(result['motion_mode_supported'])
    def test_hardware_fault_escapes_original_collector_and_never_requeries(self):self.assertTrue(self.scenario('can_in_bin','fatal')['fatal_escaped'])
    def test_hardware_fault_is_not_a_recoverable_exception(self):
        from faults import HardwareFault
        self.assertFalse(issubclass(HardwareFault,Exception));self.assertTrue(issubclass(HardwareFault,BaseException))
    def test_rgbd_intrinsics_resampling_preserves_metric_depth(self):
        import numpy as np
        from real_io import rectify_rgbd
        K=np.array([[10,0,2],[0,10,2],[0,0,1.]])
        rgb,depth,actual=rectify_rgbd({'K':K,'bgr':np.zeros((5,5,3),np.uint8),'depth_m':np.full((5,5),.7,np.float32)},{'rgb_K':K,'rgb_D':[0]*5})
        np.testing.assert_allclose(depth,.7);np.testing.assert_allclose(actual,K)
if __name__=='__main__':unittest.main()
