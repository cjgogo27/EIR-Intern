# APPLY.md ? ? PiPER ???? `guava-release`???? ??/???

- ???`/data/alice/cjtest/guava/guava-release`?HEAD `8eeed90`
- **?????????? `guava-release` ????**???? agent ???
- ??????**??**???"????"????????????
- ????? **????** ? **????????**

---

## 0. ???????? guava-release ??????

### 0.1 ????????????????

```bash
# ??/data/alice/cjtest/guava/PIPER/{MJCF,piper_assets,robosuite_piper}
# ???guava-release ?????? piper/ ??????? third_party?????????
mkdir -p /data/alice/cjtest/guava/guava-release/piper
cp -r /data/alice/cjtest/guava/PIPER/MJCF            /data/alice/cjtest/guava/guava-release/piper/
cp -r /data/alice/cjtest/guava/PIPER/piper_assets    /data/alice/cjtest/guava/guava-release/piper/
cp -r /data/alice/cjtest/guava/PIPER/robosuite_piper /data/alice/cjtest/guava/guava-release/piper/
```

### 0.2 ?? ???????? import ??

`Piper` ???? **metaclass** ??? `REGISTERED_ROBOTS`??
**`ROBOT_CLASS_MAPPING` ? `GRIPPER_MAPPING` ??? dict???????**
??? robosuite ??????????????

```
KeyError: 'Piper'                                             # ROBOT_CLASS_MAPPING ?
ValueError: No "sensor" with name gripper0_right_force_ee ...  # ?? XML ? force/torque
```

`robosuite_piper/piper_robot.py` ?? `@register_robot_class("FixedBaseRobot")`?
`robosuite_piper/__init__.py` ??? `register_gripper(PiperGripper)`?
??**???? robosuite ???????? `import robosuite_piper`**?

```python
import sys; sys.path.insert(0, "/data/alice/cjtest/guava/guava-release/piper")
import robosuite_piper          # noqa: F401  <-- ?????
```

**??????**?? `guava/sim/tasks/*.py` ???? `guava/sim/__init__.py`????
`import robosuite_piper`????? 15 ???????? `scripts/run_*.sh` ??
`PYTHONSTARTUP` ?? `sitecustomize.py`?

### 0.3 ?? `guava/sim/controllers/piper_joint_ctrl.json`

? `panda_joint_ctrl.json` ?**?? = 0**?????????????/?????
?? `type/input/output/kp/interpolation/gripper`???? `cat` ???????

**??**??????????????? 15 ????????????

```bash
cd /data/alice/cjtest/guava/guava-release
cp guava/sim/controllers/panda_joint_ctrl.json guava/sim/controllers/piper_joint_ctrl.json
grep -rl 'panda_joint_ctrl.json' guava/sim/tasks/*.py \
  | xargs sed -i 's|panda_joint_ctrl\.json|piper_joint_ctrl.json|g'
```
?????? **15 ?**?????
`apple_juice_order.py, apple_juice_reverse_order.py, bin_and_tray_simple.py,
can_in_bin.py, close_drawer.py, cube_stack_reverse.py, lemon_in_bin.py,
pick_up_carrot.py, push_basket.py, push_pot.py, red_objects_in_basket.py,
remove_cube_from_tray.py, set_table.py, shell_game.py, tomato_near_potato.py`

???????????????? `can_in_bin.py:18`??
```python
    Path(__file__).resolve().parent.parent / "controllers" / "panda_joint_ctrl.json"
```

---

## 1. `guava/sim/env.py`

### 1.1 `env.py:88-89` ?? **?????????** ?

?????
```python
        self._base_idx = self.rob.sim.model.body_name2id("fixed_mount0_base")
        self._eef_idx = self.rob.sim.model.body_name2id("gripper0_right_eef")
```
**???????** ????? PiPER ?**????**????`logs/rs_caninbin.log`??
```
body fixed_mount0_base      id=17  xpos=[-0.5  0.   0. ]
body gripper0_right_eef     id=14  xpos=[-0.30801 -0.  0.37126]
body robot0_right_hand      id=12  xpos=[-0.40083  0.  0.40128]
```
- `fixed_mount0_base` ? `default_base = "NullMount"`?`MountModel.naming_prefix = "fixed_mount{idn}_"`?? `null_mount.xml` ?? body ??? `base`
- `gripper0_right_eef` ? `piper_gripper.xml` ?? body `eef`?`GripperModel`/`MujocoXMLModel` ?????**?????**?`add_gripper` ??? `MujocoXML.merge`?????????

> ?? ?7.1 ? 1a/1b ???????**??????**????????????

### 1.2 `env.py:19` ?? **???**

?????
```python
        self._current_joints = np.zeros(7)
```
???
```python
        self._current_joints = np.zeros(6)
```
???PiPER ? 6 ???`_current_joints` ? `reset()` ???? `move()` ? IK seed ???
?? 7 ?? `arm.py:_move_to_joints` ? `.reshape(6)` ???

### 1.3 `env.py:142-145` `build_action` ?? ????

?????
```python
    def build_action(self, joints: np.ndarray) -> np.ndarray:
        """Build an 8-element action: [joints(7), gripper(1)]. 1.0=open?-1.0, 0.0=closed?+1.0."""
        g = 1.0 - self._gripper_fraction * 2.0
        return np.concatenate([joints, [g]])
```
???
```python
    def build_action(self, joints: np.ndarray) -> np.ndarray:
        """Build a 7-element action: [joints(6), gripper(1)]. 1.0=open?-1.0, 0.0=closed?+1.0."""
        g = 1.0 - self._gripper_fraction * 2.0
        return np.concatenate([joints, [g]])
```
**????????**??? ?7.1 ? 2 ??????????????
```
robots[0].action_dim = 7
```
? 6 ?? + 1 ?????

---

## 2. `guava/config.py:76-84` ?? **???**

?????????
```python
    # Arm joint limits (rad). Defaults are the Franka Panda spec ? override per
    # robot when adding new arms. `joint_rest` is the null-space bias for IK.
    joint_lower: list[float] = field(default_factory=lambda: [
        -2.8973, -1.7628, -2.8973, -3.0718, -2.8973, -0.0175, -2.8973])
    joint_upper: list[float] = field(default_factory=lambda: [
         2.8973,  1.7628,  2.8973, -0.0698,  2.8973,  3.7525,  2.8973])
    joint_rest: list[float] = field(default_factory=lambda: [
         0.0,    -0.785,   0.0,    -2.356,   0.0,     1.571,   0.785 ])
    # Home joint configuration (rad). Defaults are Franka Panda init_qpos.
    home_joints: list[float] = field(default_factory=lambda: [
         0.0, -np.pi/36,   0.0, -np.pi/2 - np.pi/3,   0.0, np.pi - 0.49, np.pi/4 ])
```
???**?????? URDF `<limit>`??? `joints:` ??? ?6 ??**??
```python
    # Arm joint limits (rad). Defaults are the Franka Panda spec ? override per
    # robot when adding new arms. `joint_rest` is the null-space bias for IK.
    # PiPER: ranges are the official piper_description.urdf <limit> values
    # (firmware >= S-V1.6-3).  See PIPER/LIMITS.md for the datasheet-vs-URDF report.
    joint_lower: list[float] = field(default_factory=lambda: [
        -2.618, 0.0, -2.967, -1.745, -1.22, -2.0944])
    joint_upper: list[float] = field(default_factory=lambda: [
         2.618, 3.14, 0.0, 1.745, 1.22, 2.0944])
    joint_rest: list[float] = field(default_factory=lambda: [
         0.0, 1.357943, -0.692505, 0.0, 0.992562, -1.687728])
    # Home joint configuration (rad). PiPER home: TCP at (0.20, 0, 0.10) with the
    # tool pointing exactly straight down.  Measured: approach-vs-(-Z) = 0.0000 deg,
    # position error 0.00000 m, min joint-limit margin 0.2274 rad.
    home_joints: list[float] = field(default_factory=lambda: [
         0.000002, 1.357943, -0.692505, 0.000009, 0.992562, -1.687728])
```
- `joint_rest` ? home ????IK ?????????????????
- ?? ??????????**???**???J2 ?90~+135?J5 ?90?J6 ?175??
  ??? `LIMITS.md` ?? "datasheet" ??**???????? `piper_sdk` ???????**

---

## 3. `guava/robot/arm.py`

### 3.1 `arm.py:70` `.reshape(7)` ? `.reshape(6)` ?? **???**

?????
```python
        target = np.asarray(target, dtype=np.float64).reshape(7)
```
???
```python
        target = np.asarray(target, dtype=np.float64).reshape(6)
```

### 3.2 `arm.py:105-108` `_MIN_GRASP_QPOS` ?? ??????????

?????
```python
        # Per-finger qpos floor ? below this the fingers are at the close limit
        # (no object between them). Tuned for Panda: fully-closed ? 0.001 m per
        # finger; thinnest realistic grasp ? 0.0025 m.
        _MIN_GRASP_QPOS = 0.0015
```
???
```python
        # Per-finger qpos floor ? below this the fingers are at the close limit
        # (no object between them).  PiPER: finger_joint1 range is [0, 0.035] and
        # 0.0 == fully closed, so 0.0015 == a 3 mm total jaw gap (0.0015 * 2).
        _MIN_GRASP_QPOS = 0.0015
```
**?? 0.0015 ?????????**?Panda ?? ? 0.001 m/??PiPER ?? = **0.000 m**??? `jaw_gap_cmd0 = -2.8e-07 m`??
?????0.0015 ?? ? 3 mm ??????"??"???

### 3.3 `arm.py:207-208` `* 2.0` ?? **?????????** ?

?????
```python
    def gripper_width(self) -> float:
        return float(self.env.gripper_qpos() * 2.0)
```
**???????** ???????`logs/verify_mjcf.json` ? `gripper_width_formula_check`??
```
stroke=0.0000 -> gripper_qpos()*2.0 = 0.00000 m ; ?? jaw gap = -0.00000 m ; |err| = 0.000000
stroke=0.0100 ->                       0.02000 m ;           0.02000 m ; |err| = 0.000000
stroke=0.0200 ->                       0.04000 m ;           0.04000 m ; |err| = 0.000000
stroke=0.0350 ->                       0.07000 m ;           0.07000 m ; |err| = 0.000000
```
?? PiPER ??**???? ? 2 = ???**?0.035 ? 0.070 m??

**?? ???????????????????????? XML ?????????**
`env.gripper_qpos()` ??? `_ref_gripper_joint_pos_indexes['right'][0]`??
`GripperModel.joints` ?**???**??????
```
_ref_gripper_joint_pos_indexes = {'right': [6, 7]}
gripper_joints = {'right': ['gripper0_right_finger_joint1', 'gripper0_right_finger_joint2']}
```
? `[0]` ?? **`finger_joint1`**?range `[0, 0.035]`??
??? `piper_gripper.xml` ? **`link7`/`finger_joint1` ??????? finger body**?
???? link8 ?????`gripper_qpos()` ??? `finger_joint2`?range `[-0.035, 0]`??
`*2.0` ????**??**???? `env.py:gripper_qpos()` ??????

```python
    def gripper_qpos(self) -> float:
        indexes = self.rob.robots[0]._ref_gripper_joint_pos_indexes['right']
        # PiPER: indexes[0] MUST be finger_joint1 (range [0, 0.035]); finger_joint2 is
        # [-0.035, 0] and would make gripper_width() negative.  See APPLY.md ?3.3.
        assert self.rob.sim.model.jnt_range[indexes[0]][0] >= 0.0, \
            "gripper_qpos() picked a negative-range finger joint; check XML body order"
        return float(self.rob.sim.data.qpos[indexes[0]])
```

### 3.4 `arm.py:138-144` `align_down()` ?? **?????????** ?

?????
```python
    def align_down(self) -> str:
        """Orient the gripper to face straight down (roll=180?, pitch=0?), preserving current yaw."""
        current_pos, current_quat = self.env.eef_pose_base()
        w, x, y, z = current_quat
        yaw = np.arctan2(2*(w*z + x*y), 1 - 2*(y*y + z*z))
        straight_down = np.array([0.0, np.cos(yaw/2), np.sin(yaw/2), 0.0])
        return self.move(current_pos.tolist(), straight_down)
```
**???????** ????? **EEF body ??? +z ? approach?????**?PiPER ???
?? `eef` ?? gripper_base ????? = **???**?? 6 ???????????? FK?
```
trial 0 yaw=-50.13? -> approach=[0,0,-1] angle_to_down=0.0000?  closing=[-0.76746,-0.6411,0] (z=+0.00000)
trial 1 yaw=-143.28?-> approach=[0,-0,-1] angle_to_down=0.0000?  closing=[-0.59795, 0.80154,0] (z=+0.00000)
...
max approach error over trials = 0.000000 deg
```
?`logs/verify_mjcf.json` ? `align_down_checks`?
`closing` ??????z ?? 0?????????????????

> ?? ?? ?7????????**`align_down()` ???????? z ? 0.15 m ?????????**?
> `move()` ??? cm ???????? PiPER ?**??????**????? bug?

---

## 4. `guava/robot/ik/ik_pose.py` ?? 4 ???

### 4.1 `ik_pose.py:49-51` URDF ???? piper URDF

?????
```python
        p.setAdditionalSearchPath(pybullet_data.getDataPath(), physicsClientId=self._client_id)
        urdf_path = os.path.join(pybullet_data.getDataPath(), "franka_panda/panda.urdf")
        self._robot = p.loadURDF(urdf_path, useFixedBase=True, physicsClientId=self._client_id)
```
???
```python
        p.setAdditionalSearchPath(pybullet_data.getDataPath(), physicsClientId=self._client_id)
        # PiPER: official URDF from agilexrobotics/piper_ros (branch noetic).
        # PyBullet resolves the URDF's `package://piper_description/meshes/*.STL`
        # against the search paths below -- verified: loadURDF succeeds and returns
        # numJoints=10 (8 non-fixed: joint1..joint6 + joint7/joint8 fingers).
        _PIPER_DESC = os.environ.get(
            "PIPER_DESCRIPTION_DIR",
            "/data/alice/cjtest/guava/guava-release/piper/piper_assets/piper_description",
        )
        p.setAdditionalSearchPath(os.path.join(_PIPER_DESC, ".."),
                                  physicsClientId=self._client_id)   # -> .../piper_assets
        p.setAdditionalSearchPath(_PIPER_DESC, physicsClientId=self._client_id)
        urdf_path = os.path.join(_PIPER_DESC, "urdf", "piper_description.urdf")
        self._robot = p.loadURDF(urdf_path, useFixedBase=True, physicsClientId=self._client_id)
```
???`ik_verify.py`??`package://` ?? `setAdditionalSearchPath(<...>/piper_assets)` +
`setAdditionalSearchPath(<...>/piper_description)` ?????`loadURDF` ???

### 4.2 `ik_pose.py:52-56` ???? + `_eef_id` ?? **????**

?????
```python
        self._joint_ids = [
            j for j in range(p.getNumJoints(self._robot, physicsClientId=self._client_id))
            if p.getJointInfo(self._robot, j, physicsClientId=self._client_id)[2] != p.JOINT_FIXED
        ][:7]
        self._eef_id = p.getNumJoints(self._robot, physicsClientId=self._client_id) - 1
```
???
```python
        # PiPER has 8 non-fixed joints (joint1..joint6 + two prismatic fingers),
        # so both the old `[:7]` slice and `numJoints - 1` are wrong: they pick up
        # the finger joints.  Select the arm by NAME and target the wrist flange
        # by NAME.
        _ARM_JOINT_NAMES = ["joint%d" % i for i in range(1, 7)]
        _EEF_LINK_NAME = "gripper_base"

        def _jid(name):
            for j in range(p.getNumJoints(self._robot, physicsClientId=self._client_id)):
                info = p.getJointInfo(self._robot, j, physicsClientId=self._client_id)
                if info[1].decode() == name:
                    return j
            raise KeyError("joint %r not found in the URDF" % name)

        def _link_id(name):
            # In pybullet the link index of a child link == the index of the joint
            # whose child it is.
            for j in range(p.getNumJoints(self._robot, physicsClientId=self._client_id)):
                info = p.getJointInfo(self._robot, j, physicsClientId=self._client_id)
                if info[12].decode() == name:
                    return j
            raise KeyError("link %r not found in the URDF" % name)

        self._joint_ids = [_jid(n) for n in _ARM_JOINT_NAMES]
        self._eef_id = _link_id(_EEF_LINK_NAME)
```
???`ik_verify.py`??
```
numJoints = 10
guava's current  _eef_id = numJoints-1 = 9 -> child link 'link8'   <-- WRONG (a finger)
correct          _eef_id = 7 -> child link 'gripper_base'
correct _joint_ids (by NAME) = [1, 2, 3, 4, 5, 6]
guava's ][:7] of non-fixed  = [1, 2, 3, 4, 5, 6, 8] -> [..., 'joint7']   <-- includes a FINGER
```

> **?????????????**?PyBullet ? `calculateInverseKinematics` ???
> **link frame**??????? `getLinkState(...)[4]`?worldLinkFramePosition????
> 4 ?????? max = **1.333e-08 m**?
> ```
> target=[0.2 0. 0.1]  IK returns 8 vals first6=[0, 1.5879, -0.2999, 0, -0.1533, 0]
>                      |frame-target|=1.333e-08   |CoM-target|=3.214e-02
> gripper_base local inertial offset = [-1.84e-04, 8.1e-05, 3.2144e-02]
> ```
> ?????? 0.03214 m "IK ??"??**??? `getLinkState` ???**?`[0]`=CoM??
> **`solve()` ???? `getLinkState` ????????? `[4]/[5]`?**

### 4.3 `ik_pose.py:102` `joints[:7]` ? `joints[:6]` ?? **???**

?????
```python
        joints_out = np.array(joints[:7], dtype=np.float64)
```
???
```python
        # PiPER returns one value per non-fixed joint (8); the arm is the first 6.
        joints_out = np.array(joints[:6], dtype=np.float64)
```
???`calculateInverseKinematics` ? PiPER ??? **8 ??**?6 arm + 2 fingers??
?? `[:6]` ???`[:7]` ???????????

---

## 5. `guava/tools/tools.py` ?? 2 ???

### 5.1 `tools.py:240` `/ 0.08` ? `/ 0.07` ?? **???**

?????
```python
    width_pct = int(round(ctx.arm.gripper_width() / 0.08 * 100))
```
???
```python
    # PiPER full-open jaw gap is 0.070 m (per-finger stroke 0.035 x 2), vs Panda 0.08.
    width_pct = int(round(ctx.arm.gripper_width() / 0.07 * 100))
```
??????`gripper_width()` ?? 0.070??? 0.08 ?? **87.5%**?
??????????????????????? 100%?

### 5.2 `tools.py:316` docstring ?? ???

?????
```python
    """Return gripper opening width in metres (~0.08 = open, ~0 = closed)."""
```
???
```python
    """Return gripper opening width in metres (~0.07 = fully open, ~0 = closed)."""
```

### 5.3 `tools.py:916` `_MIN_HOLDING_WIDTH_M` ?? ??????????

```python
_MIN_HOLDING_WIDTH_M = 0.002
```
PiPER?2 mm ??????"?????"????? = 0 mm??????????

---

## 6. `scripts/filter_trajectories.py` ?? **????????????** ?

?????`filter_trajectories.py:75-78`??
```python
                if 'gripper_width' in args:
                    w = args['gripper_width']
                    if isinstance(w, bool) or not isinstance(w, (int, float)) or not 0 <= w <= 100:
                        errors.append('gripper_width_outside_0_100')
```
**???????** ??????**???? `gripper_width`**??? `0 <= w <= 100`?
?**???**?`'gripper_width_outside_0_100'` ???????????? %??
**???????**?PiPER ? 0?100% ??? 0?100%?

> ?? ?7.1 ? 7 ??"???? Piper ??????" ?? ??**???**??????????

---

## 7. ?? ???????? PiPER ??????**"??????"??????**

??????**??????**????? `align_down()` ??? `move()` ?????

? 6-DoF ??????? IK?`feasibility.py` / `tradeoff.py`?URDF ????
??? TCP ????approach ? (0,0,-1) ????????????????

```
  x\z      0.05          0.10          0.15          0.20          0.25          0.30
  0.12  0.0/0.000     0.0/0.000     1.9/0.018     6.8/0.052    12.6/0.080    19.5/0.102
  0.16  0.0/0.000     0.0/0.000     0.8/0.006     6.1/0.038    12.0/0.065    18.7/0.087
  0.20  0.0/0.000     0.0/0.000     0.0/0.000     5.6/0.028    11.5/0.054    18.1/0.075
  0.24  0.0/0.000     0.0/0.000     0.0/0.000     5.3/0.023    11.3/0.047    17.7/0.067
  0.28  0.0/0.000     0.0/0.000     0.0/0.000     5.5/0.022    11.4/0.043    17.7/0.062
  0.32  0.0/0.000     0.0/0.000     0.7/0.003     6.2/0.022    12.0/0.041    18.0/0.058
  ??? = approach_deg / pos_err_m?URDF ???TCP y=0?
```

**??**?
1. **z ? 0.15 m**????? approach = **0.0000?**????? **0.00000 m** ? `align_down()` ??
2. **z = 0.20 m**?????? **?5.3?6.8?**????? **22?52 mm**
3. **z = 0.30 m**?**?18?**??? **58?102 mm**
4. ??????approach ??? < 2???? **0.07%**???? 264/400000??
   ?< 10??? **0.91%** ? **`align(position='left'/'right')` ??????????????**
5. ??**???**???J5 ?90??J6 ?175???**??**?`tol=2?` ? z ??? 0.150 ? **0.218 m**

**???????**?
- ?? YAML ??????? / ??????? **z ? 0.15 m**??? `base_link`?
- ?? `arm.py:move()` ?? IK ?????????? `DUMMY_IK` / `motion_debug` ???
- **`home_joints` ?? ?2 ???TCP=0.20,0,0.10?approach=0.0000???? 0.2274 rad?**

---

## 8. ??????

| # | ??:? | ?? | ?? |
|---|---|---|---|
| 1 | `guava/sim/env.py:19` | `np.zeros(7)` ? `np.zeros(6)` | 6 ?? |
| 2 | `guava/sim/env.py:88-89` | **??** | ????????? id=17/14? |
| 3 | `guava/sim/env.py:142-145` | ?? docstring | ??????? |
| 4 | `guava/config.py:76-84` | ???? + home ? 6 ?? | URDF `<limit>` + IK ?? |
| 5 | `guava/robot/arm.py:70` | `.reshape(7)` ? `.reshape(6)` | 6 ?? |
| 6 | `guava/robot/arm.py:105-108` | ???? | 0.0015 ???? |
| 7 | `guava/robot/arm.py:138-144` | **??** | FK ?? 0.000000? |
| 8 | `guava/robot/arm.py:207-208` | **??**??????? | ?? |err| < 1e-6 m |
| 9 | `guava/robot/ik/ik_pose.py:49-51` | URDF ? ?? piper URDF | loadURDF ???? |
| 10 | `guava/robot/ik/ik_pose.py:52-56` | ???? 6 ?? + `gripper_base` | `-1` ??? link8 |
| 11 | `guava/robot/ik/ik_pose.py:102` | `joints[:7]` ? `joints[:6]` | IK ?? 8 ?? |
| 12 | `guava/tools/tools.py:240` | `/0.08` ? `/0.07` | PiPER ?? 0.070 m |
| 13 | `guava/tools/tools.py:316` | docstring 0.08 ? 0.07 | ?? |
| 14 | `scripts/filter_trajectories.py:77` | **??** | ??????? |
| 15 | 15?`guava/sim/tasks/*.py` | ??? JSON ? ? `piper_joint_ctrl.json` | ?????? panda ???? |
| 16 | ?? `piper/robosuite_piper/*` | import ????? | `KeyError: 'Piper'` |

