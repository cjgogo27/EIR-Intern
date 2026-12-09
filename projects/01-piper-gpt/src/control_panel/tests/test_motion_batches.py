import json,pathlib,sys,unittest
import numpy as np
P=pathlib.Path(__file__).resolve().parents[1]
REFERENCE=P/'hardware/vendor' if (P/'hardware/vendor').is_dir() else P.parent/'work/real_repair_v2/reference'
sys.path[:0]=[str(P),str(REFERENCE)]
from motion_batches import plan_timed_batches,MotionPlanRejected
from real_deploy.lib.continuous_joint_path import timed_polyline,MAX_VELOCITY,MAX_ACCELERATION


class Tests(unittest.TestCase):
    def test_recorded_96_second_path_is_partitioned_without_shortcuts_or_faster_motion(self):
        d=json.loads((P/'tests/fixtures/home_pose_timeout_20261019.json').read_text())
        with self.assertRaisesRegex(ValueError,'90 seconds'):timed_polyline(d['start'],d['path'])
        batches=plan_timed_batches(d['start'],d['path'])
        self.assertEqual(len(batches),2)
        self.assertAlmostEqual(sum(t['duration_s'] for t in batches),d['estimated_duration_s'])
        remaining=list(d['path'])
        for i,t in enumerate(batches):
            self.assertLessEqual(t['duration_s'],90)
            self.assertFalse(t['spatial_blending'])
            q=np.array(t['positions']);times=np.array(t['times']);v=np.diff(q,axis=0)/np.diff(times)[:,None]
            self.assertLessEqual(np.max(abs(v)),MAX_VELOCITY+1e-7)
            self.assertLessEqual(np.max(abs(np.diff(v,axis=0)/np.diff(times)[1:,None])),MAX_ACCELERATION+1e-6)
            for point in q:
                if remaining and np.allclose(point,remaining[0],atol=1e-12,rtol=0):remaining.pop(0)
            if i:np.testing.assert_allclose(batches[i-1]['positions'][-1],q[0],atol=1e-12)
        self.assertEqual(remaining,[])
        np.testing.assert_allclose(batches[-1]['positions'][-1],d['path'][-1],atol=1e-12)

    def test_short_path_matches_unchanged_enpire_trajectory_exactly(self):
        start=[0.]*6;path=[[.01,0,0,0,0,0],[.02,0,0,0,0,0]]
        self.assertEqual(plan_timed_batches(start,path),[timed_polyline(start,path)])

    def test_bad_final_waypoint_rejected_before_any_batch_is_returned(self):
        with self.assertRaises(MotionPlanRejected):plan_timed_batches([0.]*6,[[.01]*6,[float('nan')]*6])

    def test_oversized_indivisible_segment_is_still_rejected(self):
        with self.assertRaisesRegex(MotionPlanRejected,'single checked segment'):plan_timed_batches([0.]*6,[[3.,0,0,0,0,0]])


if __name__=='__main__':unittest.main()
