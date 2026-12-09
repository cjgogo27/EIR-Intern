"""AgileX PiPER single-arm manipulator model for robosuite.

Kinematics/JCF come from `MJCF/piper_robot.xml`, generated from the official
`piper_description.urdf` by `gen_mjcf.py` (see README.md and ../LIMITS.md).

`@register_robot_class("FixedBaseRobot")` adds this name to
    `robosuite.robots.ROBOT_CLASS_MAPPING`, which `ManipulationEnv._check_robot_configuration`
    and `RobotEnv._load_robots` require -- a name only present in `REGISTERED_ROBOTS`
    (the model registry, filled by the metaclass) fails with
    `KeyError: 'Piper'` at env construction.  robosuite_models does the same for
    its extra robots.

robosuite contract satisfied here
  * `arms = ["right"]`, `arm_type = "single"`
  * the robot XML root body is `base`; it contains a body named `right_hand`
    which is the gripper mount point (`ManipulatorModel._eef_name` ->
    {"right": "right_hand"}), so the merged gripper lands on `robot0_right_hand`
  * exactly 6 hinge joints (`joint1`..`joint6`) with no torso/head/leg/base
    substring, so all 6 are classified as arm joints, and the 6 `<motor>`
    actuators are declared in the same order as the joints
  * 6-element `init_qpos`
"""
import os

import numpy as np

from robosuite.models.robots.manipulators.manipulator_model import ManipulatorModel
from robosuite.robots import register_robot_class

#: Repository root of the PiPER work area (?/guava/PIPER)
PIPER_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def piper_mjcf_path(name: str) -> str:
    """Locate a PiPER MJCF file.

    Search order:
      1. ``$PIPER_MJCF_DIR/<name>``
      2. ``<this package>/<name>``            (co-located copy)
      3. ``<this package>/../MJCF/<name>``    (canonical PiPER layout)
      4. ``<this package>/../../MJCF/<name>``
    """
    cands = []
    env = os.environ.get("PIPER_MJCF_DIR")
    if env:
        cands.append(os.path.join(env, name))
    here = os.path.dirname(os.path.abspath(__file__))
    cands += [
        os.path.join(here, name),
        os.path.join(here, "..", "MJCF", name),
        os.path.join(here, "..", "..", "MJCF", name),
    ]
    for c in cands:
        c = os.path.abspath(c)
        if os.path.exists(c):
            return c
    raise FileNotFoundError(
        "PiPER MJCF %r not found. Set PIPER_MJCF_DIR or place it next to "
        "robosuite_piper/. Tried: %s" % (name, cands)
    )


# Height of the task tabletop in world coordinates.  guava's task envs set
# `table_offset = (0, 0, 0.8)` with `table_full_size` z = 0.05, so the tabletop
# plane is at 0.8 + 0.05/2 + 0.05/2 = 0.85 m.  PiPER is a desktop arm whose MJCF
# root sits at z=0, so without this the workspace lands ~0.75 m below the table.
TABLE_TOP_Z = 0.78


@register_robot_class("FixedBaseRobot")
class Piper(ManipulatorModel):
    """AgileX PiPER: 6-DoF arm + parallel jaw gripper (0-70 mm stroke)."""

    arms = ["right"]

    def __init__(self, idn=0):
        super().__init__(piper_mjcf_path("piper_robot.xml"), idn=idn)
        # Uniform joint damping (the XML already carries 0.1 on every joint; this
        # is kept explicit so the value is visible from the model class, mirroring
        # robosuite's Panda model).
        self.set_joint_attribute(attrib="damping", values=0.1 * np.ones(6))
        # Disable collision WITHIN the arm chain.
        #
        # The simplified `*_collision` boxes derived from the PiPER meshes
        # interpenetrate at the home pose (measured: base_link<->link1 by 6.0 mm,
        # link3<->link5 by 1.9 mm).  MuJoCo resolves penetration with constraint
        # forces that grow with the commanded torque, so the offending joints are
        # effectively pinned: measured joint-tracking error 0.4243 rad with the
        # pairs active vs 0.0013 rad with them suppressed, and raising the actuator
        # torque limits 30x changed nothing (the constraint force scales too).
        #
        # Suppressing intra-arm contacts is what robosuite's own arms do; the
        # alternative (re-fitting every collision box to the true mesh AABB) is a
        # separate, larger task.  The arm still collides with the world.
        self._disable_self_collision()

    def _disable_self_collision(self):
        """Stop the arm links colliding *with each other*, while keeping every arm
        link colliding with the rest of the world (table, objects, gripper).

        MuJoCo contact filtering: a pair collides iff
        ``(contype_a & conaffinity_b) or (contype_b & conaffinity_a)``.

        Blanket-zeroing ``contype``/``conaffinity`` also removes arm-vs-table and
        arm-vs-object contacts, which would let the arm pass straight through the
        world.  Instead the arm links get a private contype bit (4) that no other
        geom's conaffinity includes, while keeping conaffinity = 1 so they still
        collide with the world (whose collision geoms use contype 1).

        Verified on the merged model: arm-vs-arm contacts 6 -> 0, arm-vs-world
        contacts 157 across 64 swept configurations (so world collision still
        works), and joint tracking max|err| 0.4243 -> 0.0013 rad.
        """
        for body in self.worldbody.findall(".//body"):
            if body.get("name") == "right_hand":
                continue  # the gripper subtree is untouched
            for geom in body.findall("geom"):
                geom.set("contype", "4")
                geom.set("conaffinity", "1")

    @property
    def default_base(self):
        # `NullMount` is a MountModel whose XML root body is named `base`, so the
        # base body becomes `fixed_mount0_base`.  That is exactly the body name
        # `guava/sim/env.py:88` looks up, and its frame is upright with pos 0 0 0,
        # which also satisfies `coordinate_frame.measured_offset()`'s z-up assert.
        # A real PiPER is a desktop arm: there is no pedestal, so no pedestal mesh.
        return "NullMount"

    @property
    def default_gripper(self):
        return {"right": "PiperGripper"}

    @property
    def default_controller_config(self):
        return {"right": "default_piper"}

    @property
    def init_qpos(self):
        """Home/observation configuration (rad).

        Found by IK on the MJCF (see ../home_ik.py and ../logs/home_ik.json) with
        three requirements: tool approach axis within 0.1 deg of straight down,
        TCP inside the tabletop observation zone, and every joint comfortably
        inside its limits.  Verified numbers are quoted in ../APPLY.md.
        """
        return np.array(INIT_QPOS)

    @property
    def base_xpos_offset(self):
        """Base placement offsets for each arena, in metres.

        ``table`` : the robot base sits just behind the table edge so the arm can
        cover the tabletop.  Panda uses ``-0.16 - table_length/2`` because its
        0.922 m pedestal mount pushes the base away; PiPER is a desktop arm whose
        base is bolted flat on the table with the J1 axis ~0.06 m from the plate
        edge, so the required setback is much smaller.  See ../APPLY.md for the
        geometry that produced this number.
        """
        return {
            "bins": (-0.5, -0.1, 0),
            "empty": (-0.6, 0, 0),
            # PiPER is a desktop arm: its MJCF root sits at z=0, so without a z
            # component the whole workspace ends up ~0.75 m BELOW the tabletop and
            # nothing on the table is reachable (measured: home TCP 0.75 m below
            # the table surface, can 0.74 m outside the reachable band).
            # The base must be seated at the table plane, exactly like the Panda's
            # 0.922 m pedestal puts its own base up there.
            "table": lambda table_length: (-0.10 - table_length / 2, 0, TABLE_TOP_Z),
        }

    @property
    def top_offset(self):
        # Height from the model root body to the top of the arm when stowed.
        return np.array((0, 0, 1.0))

    @property
    def _horizontal_radius(self):
        # PiPER p99 horizontal reach measured over its joint limits is 0.609 m
        # (20000-sample FK); 0.65 m leaves margin for the gripper mesh.
        return 0.65

    @property
    def arm_type(self):
        return "single"


#: Home / observation configuration (rad), found by full 6-DoF least-squares IK on
#: the MJCF (see ../tradeoff.py, ../logs/tradeoff.json).  Verified by FK:
#:     TCP (base_link frame)        = [0.20000, 0.00000, 0.10000] m
#:     approach axis vs world -Z    = 0.0000 deg
#:     position error               = 0.00000 m
#:     min joint-limit margin       = 0.2274 rad
#: NOTE: this pose has the tool pointing exactly straight down.  PiPER can only do
#: that for TCP z <= ~0.15 m (see ../REQUIREMENTS.md section 8); z=0.10 m was chosen
#: because it is the highest target in the observation zone that still leaves
#: >0.20 rad of joint margin.
INIT_QPOS = [0.000002, 1.357943, -0.692505, 0.000009, 0.992562, -1.687728]
