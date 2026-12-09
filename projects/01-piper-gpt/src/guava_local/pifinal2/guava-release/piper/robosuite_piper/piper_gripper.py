"""AgileX PiPER parallel-jaw gripper model for robosuite.

Structure mirrors robosuite's `PandaGripper` exactly, because the PiPER gripper
is mechanically the same class of device (two opposed prismatic fingers, one
abstract open/close command):

  * XML root body is `right_hand` (the gripper_base frame == link6 frame)
  * a body named `eef` must exist: `GripperModel.__init__` looks it up via
    `correct_naming("eef")` to compute `rotation_offset`
  * joints are `finger_joint1` / `finger_joint2`, so after robosuite prefixes
    them with `gripper0_right_` they become
    `gripper0_right_finger_joint1` / `gripper0_right_finger_joint2`; the first
    one (`finger_joint1`, in link7, document order) is the one that
    `env.gripper_qpos()` reads
  * joint ranges are `[0, 0.035]` and `[-0.035, 0]`, i.e. opposed travel, which
    is why the two actuators have mirrored `ctrlrange` values exactly like Panda
  * `dof == 1`: one abstract action, expanded to two actuator commands of
    opposite sign by `format_action`
"""
import numpy as np

from robosuite.models.grippers.gripper_model import GripperModel

from .piper_robot import piper_mjcf_path


class PiperGripperBase(GripperModel):
    """Two-finger parallel gripper, 0-70 mm stroke."""

    def __init__(self, idn=0):
        super().__init__(piper_mjcf_path("piper_gripper.xml"), idn=idn)

    def format_action(self, action):
        return action

    @property
    def init_qpos(self):
        # Half open.  The GRIP controller starts with a zero abstract command,
        # which maps to the midpoint of each actuator range, so the initial
        # qpos must be the midpoint too (Panda uses +-0.020833 of +-0.04).
        return np.array([0.0175, -0.0175])

    @property
    def _important_geoms(self):
        return {
            "left_finger": ["link7_collision", "link7_pad_collision"],
            "right_finger": ["link8_collision", "link8_pad_collision"],
            "left_fingerpad": ["link7_pad_collision"],
            "right_fingerpad": ["link8_pad_collision"],
        }

    @property
    def _important_sites(self):
        return {
            "grip_site": "grip_site",
            "grip_cylinder": "grip_site_cylinder",
            "ee": "ee",
            "ee_x": "ee_x",
            "ee_y": "ee_y",
            "ee_z": "ee_z",
        }


class PiperGripper(PiperGripperBase):
    """Single-action wrapper (identical semantics to robosuite's PandaGripper).

    One abstract action in [-1, 1]; -1 opens, +1 closes. The two finger
    actuators receive opposite signs, because their `ctrlrange`s are mirrored.
    """

    def format_action(self, action):
        assert len(action) == self.dof, (
            "PiperGripper expects a %d-element action, got %d" % (self.dof, len(action))
        )
        self.current_action = np.clip(
            self.current_action + np.array([-1.0, 1.0]) * self.speed * np.sign(action),
            -1.0, 1.0,
        )
        return self.current_action

    @property
    def speed(self):
        # 0.2 matches PandaGripper.  PiPER's stroke is 70 mm vs Panda's 80 mm, so
        # the physical closing speed is within 13% of Panda's; keep it simple.
        return 0.2

    @property
    def dof(self):
        return 1
