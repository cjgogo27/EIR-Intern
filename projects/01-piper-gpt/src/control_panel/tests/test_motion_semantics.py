import pathlib,sys,unittest,json,numpy as np
from scipy.spatial.transform import Rotation
P=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(P));V=P/'hardware/vendor' if (P/'hardware/vendor').is_dir() else P.parent/'work/real_repair_v2/reference';sys.path.insert(0,str(V));sys.path.insert(0,str(P/'hardware/runtime' if (P/'hardware/runtime').is_dir() else P.parent/'work/real_repair_v2/runtime'))
from motion_adapter import PhysicalRotationGuard,supported_stationary_hold,normalize_near_zero_path
from real_deploy.lib.safety import SafetyConfig,SafetyError
from real_io import oriented_box_hits
class Tests(unittest.TestCase):
    def test_euler_singularity_is_not_a_large_physical_rotation(self):
        value=PhysicalRotationGuard.check_ee_rot_step([-19.149,88.827,-20.943],[-32.1029504,89.0596491,-34.0747924],SafetyConfig());self.assertAlmostEqual(value,.37770665,places=5)
    def test_actual_large_spatial_rotation_remains_blocked(self):
        with self.assertRaises(SafetyError):PhysicalRotationGuard.check_ee_rot_step([0,0,0],[0,0,13],SafetyConfig())
        with self.assertRaises(SafetyError):PhysicalRotationGuard.check_ee_rot_step([0,0,0],[10,10,0],SafetyConfig())
    def test_relaxed_workspace_removes_only_fixed_box_and_keeps_finite_targets(self):
        guard=PhysicalRotationGuard(workspace_blocking=False);guard.check_ee_workspace([450,0,90],guard.cfg)
        with self.assertRaises(SafetyError):PhysicalRotationGuard().check_ee_workspace([450,0,90],guard.cfg)
        with self.assertRaises(SafetyError):guard.check_ee_workspace([float('nan'),0,100],guard.cfg)
        with self.assertRaises(SafetyError):guard.gate_joint_move([0]*6,[0,.01,.1,0,0,0])
    def test_rotated_empty_aabb_corner_is_not_collision(self):
        box=(np.zeros(3),Rotation.from_euler('z',45,degrees=True).as_matrix(),np.array([-1,-.1,-.1]),np.array([1,.1,.1]));points=np.array([[.6,-.6,0],[.6,.6,0]])
        np.testing.assert_array_equal(oriented_box_hits(points,box,.02),[False,True])
    def test_metric_padding_keeps_true_clearance_but_not_inflated_corners(self):
        box=(np.zeros(3),np.eye(3),np.zeros(3),np.ones(3)*.1)
        points=np.array([[.119,0,0],[.119,.119,0],[.12,0,0],[.1,.1,.1]])
        np.testing.assert_array_equal(oriented_box_hits(points,box,.02),[True,False,True,True])
    def test_recorded_j4_nonarrival_target_has_pose_bounded_zero_candidate(self):
        from real_deploy.lib.piper_kinematics import PiperGeometry
        from geometry import Geometry
        cfg=SafetyConfig();g=Geometry(PiperGeometry(V/'assets/piper_description.urdf'),list(zip(cfg.joint_min_rad,cfg.joint_max_rad)),[0,0,.0655],[0,0,.1425],{},np.eye(4))
        q=[.08687640326868445,.9259826078948822,-1.205286849387508,-.0018185353903558239,1.1522332260579047,-1.6011194358003442]
        path,report=normalize_near_zero_path(g,[q],g.tcp_pose(q))
        self.assertEqual(path[0][3],0);self.assertEqual(report['modified_joint_values'],1);self.assertAlmostEqual(report['maximum_tcp_deviation_mm'],.2600975,places=5);self.assertLess(report['maximum_rotation_deviation_deg'],.5)
        self.assertFalse(report['arrival_tolerance_changed'])
    def test_zero_candidate_that_exceeds_pose_bound_remains_original(self):
        import types
        def pose(q):
            T=np.eye(4);T[0,3]=q[0];return T
        g=types.SimpleNamespace(check_joints=lambda q:None,tcp_pose=pose);q=[.008,0,0,0,0,0]
        path,report=normalize_near_zero_path(g,[q],pose(q));self.assertEqual(path,[q]);self.assertEqual(report['modified_joint_values'],0)
    def test_collector_reference_is_downward_without_automatic_movement(self):
        from real_deploy.lib.piper_kinematics import PiperGeometry
        reference=json.loads((P/'collector_home_reference.json').read_text());g=PiperGeometry(V/'assets/piper_description.urdf');R=g.link6_transform(reference['init_qpos'])[:3,:3]
        self.assertLess(float(R[2,2]),-.999);self.assertEqual(reference['source_sha256'],'2bde8ec0654d48ac2d9715e051d8c88bfc11f420fae8076e0f516cf0c58f9467')
    def test_supported_preparation_requires_fresh_idle_after_measured_hold(self):
        from unittest.mock import patch
        import motion_adapter,types
        from fake_piper import Robot,Clock
        from real_deploy.lib.piper_kinematics import PiperGeometry
        clock=Clock();g=types.SimpleNamespace(fk=PiperGeometry(V/'assets/piper_description.urdf'),check_joints=lambda q:None,check_path=lambda *a,**k:None);robot=Robot(g,clock);robot.force_busy=True;original=robot._sdk.JointCtrl
        def hold(*values):original(*values);robot.force_busy=False
        robot._sdk.JointCtrl=hold;before=robot.q.copy()
        with patch.object(motion_adapter,'time',clock):result=supported_stationary_hold(robot,g,{'table_uncertainty_m':.008,'table_plane_base':[0,0,0]},lambda *a:None)
        self.assertEqual(result.motion_status,0);self.assertEqual(len(robot.commands),1);np.testing.assert_allclose(robot.q,before,atol=.00001)
    def test_supported_preparation_never_calls_a_stuck_busy_flag_success(self):
        from unittest.mock import patch
        import motion_adapter,types
        from fake_piper import Robot,Clock
        from real_deploy.lib.piper_kinematics import PiperGeometry
        clock=Clock();g=types.SimpleNamespace(fk=PiperGeometry(V/'assets/piper_description.urdf'),check_joints=lambda q:None,check_path=lambda *a,**k:None);robot=Robot(g,clock);robot.force_busy=True
        with patch.object(motion_adapter,'time',clock):
            with self.assertRaisesRegex(RuntimeError,'未报告真实到位'):supported_stationary_hold(robot,g,{'table_uncertainty_m':.008,'table_plane_base':[0,0,0]},lambda *a:None)
        self.assertEqual(len(robot.commands),1)
