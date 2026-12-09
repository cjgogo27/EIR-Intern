import unittest,pathlib,sys,tempfile,threading,types,json
import numpy as np
from scipy.spatial.transform import Rotation
P=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(P));REFERENCE=P/'hardware/vendor' if (P/'hardware/vendor').is_dir() else P.parent/'work/real_repair_v2/reference';RUNTIME=P/'hardware/runtime' if (P/'hardware/runtime').is_dir() else P.parent/'work/real_repair_v2/runtime';sys.path[:0]=[str(REFERENCE),str(RUNTIME)]
from real_io import RealDriver,RealArm,filter_obstacle_points,filter_points
from faults import HardwareFault,StopRequested
from geometry import Geometry
from real_deploy.lib.piper_kinematics import PiperGeometry
from real_deploy.lib.safety import SafetyConfig,SafetyGuard

from fake_piper import Robot,Clock
class Tests(unittest.TestCase):
    def setUp(self):
        from real_deploy.lib import continuous_joint_path
        self.stream=continuous_joint_path;self.clock=Clock();self.original_time=self.stream.time;self.stream.time=self.clock
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name);cfg=SafetyConfig();g=Geometry(PiperGeometry(REFERENCE/'assets/piper_description.urdf'),list(zip(cfg.joint_min_rad,cfg.joint_max_rad)),[0,0,.0655],[0,0,.1425],json.loads((REFERENCE/'real_deploy/assets/piper_obstacle_bounds.json').read_text())['bounds_mm'],np.eye(4));self.robot=Robot(g,self.clock);self.driver=RealDriver(self.robot,types.SimpleNamespace(video=None),g,{'preparation_root':str(self.root),'speed_percent':3},{'table_plane_base':[0,0,0],'table_uncertainty_m':.008,'position_uncertainty_m':.015},self.root,threading.Event(),lambda *args:None);self.driver.scene=lambda:((np.empty((0,3)),None),(np.empty((0,3)),None))
    def tearDown(self):self.stream.time=self.original_time;self.tmp.cleanup()
    def test_same_exact_tcp_goal_passes_guard_and_reports_real_feedback(self):
        goal=self.driver.geometry.tcp_pose(self.robot.q);goal[2,3]+=.005;self.assertEqual(self.driver.move(goal),'success');self.assertTrue(self.robot.commands);np.testing.assert_allclose(self.driver.geometry.tcp_pose(self.robot.q)[:3,3],goal[:3,3],atol=.001)
    def test_bad_late_segment_dispatches_zero_commands(self):
        q=self.robot.q.copy();good=q+np.array([0,.01,0,0,0,0]);bad=q.copy();bad[1]=4;self.driver.geometry.pose_path=lambda *a:([good,bad],'fixture')
        result=self.driver.move(self.driver.geometry.tcp_pose(q));self.assertTrue(result.startswith('ik_rejected:'));self.assertEqual(self.robot.commands,[])
    def test_controller_error_is_fatal_and_not_a_retryable_tool_failure(self):
        self.robot.fail=True;goal=self.driver.geometry.tcp_pose(self.robot.q);goal[2,3]+=.005
        with self.assertRaises(HardwareFault):self.driver.move(goal)
        self.assertEqual(len(self.robot.commands),1)
    def test_feedback_drift_resyncs_then_faults_after_max_resyncs(self):
        # Phase 1 语义：跟踪漂移不再"一条命令就熔断"，而是先重同步；超过上限才熔断。
        move=self.robot._sdk.JointCtrl;grow={'n':0}
        def drift(*q):
            move(*q);grow['n']+=1;self.robot.q[0]+=.004*grow['n']   # 累积漂移，直到超过 8 度阈值
        self.robot._sdk.JointCtrl=drift;goal=self.driver.geometry.tcp_pose(self.robot.q);goal[2,3]+=.05
        with self.assertRaises(HardwareFault):self.driver.move(goal)
        events=[e.get('event') for e in self.robot.logs]
        self.assertIn('continuous_divergence_resync',events)
        self.assertGreater(len(self.robot.commands),1)
    def test_stop_marker_blocks_state_and_motion(self):
        (self.root/'STOP').touch()
        with self.assertRaises(StopRequested):self.driver.state()
        self.assertEqual(self.robot.commands,[])
    def test_release_only_opens_and_never_moves_the_arm(self):
        from collection_source import selected
        calls=[];scope={'json':json};ref=P/'reference' if (P/'reference').is_dir() else P.parent/'work/collection_real_alignment_20261018/frozen_reference';selected(ref,'source/guava/tools/piper_tools.py',{'release','_invalidate'},scope);ctx=types.SimpleNamespace(arm=types.SimpleNamespace(release=lambda:calls.append('open') or 'released'),was_holding=True)
        self.assertEqual(scope['release'](ctx),'released');self.assertEqual(calls,['open']);self.assertFalse(ctx.was_holding)
    def test_measured_self_returns_use_existing_registration_bound(self):
        box=(np.zeros(3),np.eye(3),[(np.zeros(3),np.eye(3),np.array([-.05]*3),np.array([.05]*3))])
        points=np.array([[.054,0,0],[.056,0,0],[.069,0,0],[.09,0,0]])
        self.assertEqual(len(filter_points(points,box)[0]),4)
        kept,mask=filter_obstacle_points(points,box,.015)
        np.testing.assert_array_equal(mask,[False,False,True,True]);np.testing.assert_allclose(kept,points[2:])
    def test_retained_nearby_external_obstacle_still_blocks_motion(self):
        from scipy.spatial import cKDTree
        q=self.robot.q;cloud=self.driver.geometry.bodies(q,.1)['link2'];point=cloud.mean(0);scene=((point[None,:],cKDTree(point[None,:])),(np.empty((0,3)),None))
        with self.assertRaisesRegex(ValueError,'Observed scene intersects link2'):self.driver.collision_scene(q,[],scene)
    def test_relaxed_observed_collision_is_logged_and_does_not_block(self):
        from scipy.spatial import cKDTree
        self.driver.cfg['execution_profile']='collector_relaxed';q=self.robot.q;cloud=self.driver.geometry.bodies(q,.1)['link2'];point=cloud.mean(0);scene=((point[None,:],cKDTree(point[None,:])),(np.empty((0,3)),None))
        self.driver.collision_scene(q,[],scene);rows=[json.loads(x) for x in (self.root/'io_events.jsonl').read_text().splitlines()]
        self.assertTrue(any(x['type']=='collision_advisory' and x['blocking'] is False for x in rows));self.assertEqual(self.robot.commands,[])
    def test_path_check_uses_show_harness_model(self):
        # Show-Harness 安全模型：不做全机身桌面净空，也不做点云/障碍盒碰撞。
        from unittest.mock import patch
        self.driver.cfg['execution_profile']='show_harness';q=self.robot.q
        with patch.object(self.driver.geometry,'check_path',return_value={}) as check:
            self.driver.check_geometry_path(q,[],[{'name':'target','bounds_table_m':[[0,0,0],[1,1,1]]}],.1)
        check.assert_not_called()
        # 逐帧不再校验关节限位（SH 不做；真机会稳定停在限位上），改为夹紧语义。
        bad_q=q.copy();bad_q[1]=4
        self.driver.check_geometry_path(bad_q,[],[],.1)
    def test_tip_floor_is_the_only_table_protection(self):
        # 指尖 z_floor 仍然生效；把地板抬到不可能的高度必须被拒绝。
        self.driver.cfg['execution_profile']='show_harness';q=self.robot.q
        self.driver.check_geometry_path(q,[],[],.1)
        saved=self.driver.cfg.get('z_floor_mm',0.0)
        try:
            self.driver.cfg['z_floor_mm']=100000.0;self.driver.cfg['tip_contact_offset_mm']=135.7
            with self.assertRaisesRegex(ValueError,'Tip below z_floor'):self.driver.check_geometry_path(q,[],[],.1)
        finally:
            self.driver.cfg['z_floor_mm']=saved
    def test_optional_collision_scene_can_fail_but_hardware_fault_still_aborts(self):
        from unittest.mock import patch
        self.driver.cfg['execution_profile']='collector_relaxed'
        with patch.object(self.driver,'_scene_data',side_effect=RuntimeError('no optional target cloud')):
            scene=RealDriver.scene(self.driver);self.assertIsNone(scene[0][1])
        with patch.object(self.driver,'_scene_data',side_effect=HardwareFault('camera unavailable')):
            with self.assertRaises(HardwareFault):RealDriver.scene(self.driver)
    def test_intermediate_busy_is_allowed_but_terminal_true_idle_required(self):
        goal=self.driver.geometry.tcp_pose(self.robot.q);goal[2,3]+=.005;self.assertEqual(self.driver.move(goal),'success');self.assertTrue(self.robot.logs[-1]['terminal_idle_confirmed']);self.assertTrue(any(s['motion_status']==1 for s in self.robot.logs[-1]['samples']))
    def test_terminal_arrival_uses_joint_stability_not_the_status_flag(self):
        # 控制器可能长期把 motion_status 挂在 1（实测 286 帧全 1）。
        # 只要关节进入容差并连续稳定，就判到位，绝不能因此超时。
        self.robot.force_busy=False
        send=self.robot._sdk.JointCtrl
        def stuck(*q):send(*q);self.robot.force_busy=True
        self.robot._sdk.JointCtrl=stuck;goal=self.driver.geometry.tcp_pose(self.robot.q);goal[2,3]+=.005
        self.assertEqual(self.driver.move(goal),'success')
        self.assertIsNone(self.robot.motion_inhibited_reason)
        self.assertTrue(self.robot.logs[-1]['terminal_idle_confirmed'])
    def test_terminal_arrival_still_faults_when_joints_never_reach_tolerance(self):
        # 指令被静默丢弃、关节始终不动 -> 仍必须中止并熔断。
        self.robot._sdk.JointCtrl=lambda *q:None
        goal=self.driver.geometry.tcp_pose(self.robot.q);goal[2,3]+=.05
        with self.assertRaisesRegex(HardwareFault,'tracking error|terminal arrival timed out|跟踪位置误差|divergence persisted'):self.driver.move(goal)
    def test_enpire_zero_planning_avoids_characterized_j4_fractional_target(self):
        # Characterize the observed controller: tiny J4 targets leave actual
        # J4 at zero and busy; an exact zero target can genuinely finish idle.
        q=np.array([.0868764033,.9259826079,-1.2052868494,-.0018185354,1.1522332261,-1.6011194358]);self.robot.q=q.copy();self.robot.q[3]=0
        send=self.robot._sdk.JointCtrl
        def deadband(*raw):
            send(*raw)
            if abs(raw[3])<500:self.robot.q[3]=0;self.robot.force_busy=raw[3]!=0
        self.robot._sdk.JointCtrl=deadband
        goal=self.driver.geometry.tcp_pose(q);self.assertEqual(self.driver.move(goal),'success')
        self.assertTrue(self.robot.commands);self.assertTrue(all(v[3]==0 for v in self.robot.commands));self.assertEqual(self.robot.read_state().motion_status,0)
        T=self.driver.geometry.tcp_pose(self.robot.q);self.assertLess(np.linalg.norm(T[:3,3]-goal[:3,3]),.001)
    def test_failed_tool_feedback_records_partial_execution_and_actual_pose(self):
        self.driver.before_tool(None,'home_pose',{});self.driver.arm_motion_batches+=2;self.robot.q[1]+=.02
        text=self.driver.failed_tool_feedback();self.assertIn('"completed_arm_motion_batches_in_this_tool": 2',text);self.assertIn('do not assume rollback',text)
    def test_recorded_long_path_executes_two_batches_with_real_idle_between(self):
        d=json.loads((P/'tests/fixtures/home_pose_timeout_20261019.json').read_text())
        self.robot.q=np.array(d['start']);self.driver.cfg['execution_profile']='collector_relaxed';self.robot.guard.workspace_blocking=False
        self.driver.geometry.pose_path=lambda *a:(d['path'],'recorded')
        self.assertEqual(self.driver.move(np.array(d['goal'])),'success')
        self.assertEqual(self.driver.arm_motion_batches,2)
        self.assertEqual(len(self.robot.logs),2)
        self.assertTrue(all(r['terminal_idle_confirmed'] for r in self.robot.logs))
        self.assertTrue(all(r['before']['motion_status']==0 for r in self.robot.logs))
        np.testing.assert_allclose(self.robot.q,d['path'][-1],atol=.00002)
    def test_timing_rejection_is_recoverable_and_does_not_count_previous_commands(self):
        from unittest.mock import patch
        from motion_batches import MotionPlanRejected
        self.robot.last_motion_sent=True;self.driver.arm_motion_batches=7;self.driver.physical_execution=True
        goal=self.driver.geometry.tcp_pose(self.robot.q);goal[2,3]+=.005
        with patch('motion_batches.plan_timed_batches',side_effect=MotionPlanRejected('fixture pre-dispatch rejection')):
            self.assertTrue(self.driver.move(goal).startswith('motion_plan_rejected:'))
        self.assertEqual(self.robot.commands,[]);self.assertEqual(self.driver.arm_motion_batches,7)
        self.assertTrue(self.driver.physical_execution);self.assertIsNone(self.robot.motion_inhibited_reason)
    def test_first_batch_controller_fault_prevents_dispatch_of_second_batch(self):
        from unittest.mock import patch
        from real_deploy.lib.continuous_joint_path import timed_polyline
        q=self.robot.q;batch=timed_polyline(q.tolist(),[(q+.0001).tolist()]);self.robot.fail=True
        goal=self.driver.geometry.tcp_pose(q);goal[2,3]+=.005
        with patch('motion_batches.plan_timed_batches',return_value=[batch,batch]):
            with self.assertRaises(HardwareFault):self.driver.move(goal)
        self.assertEqual(len(self.robot.commands),1);self.assertEqual(self.driver.arm_motion_batches,1)
if __name__=='__main__':unittest.main()
