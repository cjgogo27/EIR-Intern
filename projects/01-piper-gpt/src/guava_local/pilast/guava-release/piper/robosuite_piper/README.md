# robosuite_piper ? AgileX PiPER for robosuite

AgileX PiPER (6-DoF + parallel jaw gripper) model classes for robosuite, plus the
MJCF generated from the official `piper_description.urdf`.

## Files

| File | Purpose |
|---|---|
| `piper_robot.py` | `Piper(ManipulatorModel)` ? arm only (6 hinge joints, 6 `<motor>` actuators) |
| `piper_gripper.py` | `PiperGripper(GripperModel)` ? 2 opposed prismatic fingers, 0?70 mm |
| `piper_joint_ctrl.json` | Guava's controller config (identical content to `panda_joint_ctrl.json`) |
| `default_piper.json` | robosuite `default_controller_config` target (OSC_POSE, mirrors `default_panda.json`) |
| `../MJCF/piper_robot.xml` | arm MJCF (generated) |
| `../MJCF/piper_gripper.xml` | gripper MJCF (generated) |

## Locating the MJCF

`piper_mjcf_path(name)` searches, in order:
1. `$PIPER_MJCF_DIR/<name>`
2. `<robosuite_piper>/<name>`
3. `<robosuite_piper>/../MJCF/<name>`   ? the canonical PiPER layout
4. `<robosuite_piper>/../../MJCF/<name>`

Mesh `file=` paths inside the XML are **relative to the XML's own directory**
(`../piper_assets/piper_description/meshes/*.STL`); robosuite's
`MujocoXML.resolve_asset_dependency` turns them into absolute paths, so the XML must
stay in a directory from which that relative path resolves. Keep `MJCF/` and
`piper_assets/` as siblings.

## Required registration (two different registries!)

robosuite has **two** registries and only one is automatic:

| Registry | Filled by | Consequence if missing |
|---|---|---|
| `robosuite.models.robots.REGISTERED_ROBOTS` | `RobotModelMeta` metaclass ? **automatic** | ? |
| `robosuite.robots.ROBOT_CLASS_MAPPING` | **manual** ? `@register_robot_class("FixedBaseRobot")` | `KeyError: 'Piper'` in `ManipulationEnv._check_robot_configuration` |
| `robosuite.models.grippers.GRIPPER_MAPPING` | **manual** ? `register_gripper(cls)` (`GripperModel` has **no** metaclass) | `AssertionError: Unknown end effector name: PiperGripper` |

Both manual registrations are already performed by importing this package:
```python
import robosuite_piper          # noqa: F401
```
**Do this before constructing any robosuite environment.**

## Usage

```python
import robosuite_piper                      # registers Piper / PiperGripper
from robosuite.controllers.composite.composite_controller_factory import (
    load_composite_controller_config)
ctrl = load_composite_controller_config(
    controller="<...>/robosuite_piper/piper_joint_ctrl.json")

env = MyTask(robots="Piper", gripper_types="PiperGripper", controller_configs=ctrl, ...)
obs = env.reset()
# -> sim.model.nq = 22, nu = 8, robots[0].action_dim = 7
```

## Robot XML contract (what robosuite needs, and where it is)

| robosuite expects | Provider |
|---|---|
| one root body | `<body name="base">` in `piper_robot.xml` ? `robot0_base` |
| `ManipulatorModel._eef_name == {"right": "right_hand"}` | `<body name="right_hand">` inside `link6` |
| all 6 arm joints classified as arm joints | names `joint1`..`joint6` (no `torso`/`head`/`leg`/`base` substring) |
| actuator order == joint order | 6 `<motor>` named `torq_j1`..`torq_j6`, declared in joint order |
| gripper mounts on a body | gripper XML's first `<body>` is merged onto `robot0_right_hand` |
| a body literally named `eef` **before** prefixing | `<body name="eef">` in the gripper XML ? `GripperModel.__init__` looks it up |
| `force_ee` / `torque_ee` sensors | `<sensor><force/><torque/></sensor>` on site `ft_frame` |

Verified naming after prefixing:
```
joints     : robot0_joint1..6 , gripper0_right_finger_joint1/2
bodies     : robot0_base, robot0_link1..6, robot0_right_hand,
             gripper0_right_right_hand, gripper0_right_eef,
             gripper0_right_link7/8
actuators  : robot0_torq_j1..6 , gripper0_right_gripper_finger_joint1/2
```

## Actuator types (do not "fix" these)

* **arm = `<motor>` (torque).** robosuite's `JointPositionController.run_controller()`
  returns **torques** and `FixedBaseRobot.control()` writes them into `sim.data.ctrl`;
  every stock arm MJCF in robosuite (panda/sawyer/iiwa/ur5e/kinova3/jaco/xarm7) uses
  `<motor>`, zero use `<position>`.
* **gripper = `<position>`.** `SimpleGripController.run_controller()` maps the abstract
  action through `bias + weight * desired` onto `actuator_ctrlrange`, so `<position>`
  with `ctrlrange="0 0.035"` / `"-0.035 0"` is right ? same shape as Panda's gripper.

## Gripper semantics

`finger_joint1 ? [0, 0.035]`, `finger_joint2 ? [-0.035, 0]`, opposed travel.
One abstract action in `[-1, 1]` (`-1` opens, `+1` closes) is expanded to two actuator
commands of opposite sign by `PiperGripper.format_action` ? exactly like `PandaGripper`,
which is required because the two `ctrlrange`s are mirrored.

**`gripper0_right_finger_joint1` must remain the FIRST finger body in the XML**, because
Guava's `RoboSEnv.gripper_qpos()` reads
`_ref_gripper_joint_pos_indexes['right'][0]` and multiplies by 2 to get the total
opening. `finger_joint2`'s range is negative and would silently produce a negative width.
