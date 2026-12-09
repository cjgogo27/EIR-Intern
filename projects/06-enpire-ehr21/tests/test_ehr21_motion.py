import math
from types import SimpleNamespace
import unittest

from enpire.env.forge.ehr21.motion import JOINT_NAMES, decode_feedback, probe_spec, probe_frame


class ProtocolTests(unittest.TestCase):
    def feedback(self):
        return SimpleNamespace(frame_type=254, joint_states=SimpleNamespace(
            is_activated=True, position=[.5]*21, velocity=[0.]*21, torque=[0.]*21,
            p_mask=[True]*21, v_mask=[False]*21, t_mask=[False]*21))

    def test_masks_and_gripper_units(self):
        message=self.feedback()
        message.joint_states.p_mask[4]=False
        result=decode_feedback(message, JOINT_NAMES)
        self.assertNotIn('l_arm_2', result['position'])
        self.assertEqual(result['velocity'], {})
        self.assertEqual(result['position_units']['l_fg_0'], 'opening_0_closed_1_open')

    def test_reject_foreign_layout_and_nonfeedback(self):
        message=self.feedback()
        message.frame_type=1
        with self.assertRaises(ValueError): decode_feedback(message, JOINT_NAMES)
        message.frame_type=254
        message.joint_states.t_mask.pop()
        with self.assertRaises(ValueError): decode_feedback(message, JOINT_NAMES)
        with self.assertRaises(ValueError): decode_feedback(self.feedback(), JOINT_NAMES[::-1])

    def spec(self, **kwargs):
        args=dict(names=JOINT_NAMES, limits={n:{'lower':-1,'upper':1} for n in JOINT_NAMES},
                  positions={n:.5 for n in JOINT_NAMES}, joint='l_arm_4', delta=math.radians(1), duration=6)
        args.update(kwargs)
        return probe_spec(**args)

    def test_roundtrip_and_exact_ownership(self):
        spec=self.spec()
        for elapsed, expected in [(0,.5),(3,.5+math.radians(1)),(6,.5),(7,.5)]:
            frame=probe_frame(spec,elapsed)
            self.assertEqual(frame['frame_type'],1)
            self.assertAlmostEqual(frame['position'][6],expected)
            self.assertEqual(sum(frame['p_mask']),1)
            self.assertTrue(frame['p_mask'][6])
            self.assertFalse(any(frame['v_mask']) or any(frame['t_mask']))
            self.assertTrue(all(len(frame[k])==21 for k in ['position','velocity','torque','p_mask','v_mask','t_mask']))

    def test_probe_rejections(self):
        for kwargs in [{'delta':.1},{'delta':float('nan')},{'duration':1},{'joint':'torso_1'},
                       {'positions':{'l_arm_4':.1}}, {'joint':'l_fg_0','delta':.06},
                       {'positions':{n:1. for n in JOINT_NAMES}}, {'duration':True}]:
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError): self.spec(**kwargs)

    def test_gripper_roundtrip_uses_opening(self):
        spec=self.spec(joint='l_fg_0',delta=.03)
        self.assertAlmostEqual(probe_frame(spec,3)['position'][17],.53)


if __name__=='__main__': unittest.main()
