"""AgileX PiPER (6-DoF + parallel gripper) models for robosuite.

Importing this package registers `Piper` and `PiperGripper` with robosuite's
factories, so `robosuite.environments.manipulation...` can be built with
`robots="Piper"` and `gripper_type="PiperGripper"`.

    from robosuite.models.robots import REGISTERED_ROBOTS
    import robosuite_piper                      # noqa: F401
    assert "Piper" in REGISTERED_ROBOTS
"""
from robosuite.models.grippers import register_gripper

from .piper_gripper import PiperGripper, PiperGripperBase   # noqa: F401
from .piper_robot import Piper                               # noqa: F401

# robosuite's gripper registry is a plain dict updated by an explicit helper --
# `GripperModel` has NO auto-registering metaclass (unlike `RobotModel`), so the
# classes must be registered by hand or `gripper_factory("PiperGripper")` fails.
register_gripper(PiperGripper)
register_gripper(PiperGripperBase)

__all__ = ["Piper", "PiperGripper", "PiperGripperBase", "piper_mjcf_path", "PIPER_ROOT"]

from .piper_robot import piper_mjcf_path, PIPER_ROOT         # noqa: F401
