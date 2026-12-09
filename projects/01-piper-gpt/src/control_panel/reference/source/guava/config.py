from __future__ import annotations
import os
from dataclasses import dataclass, field
from typing import Literal
import numpy as np


@dataclass
class CameraConfig:
    name: str = "frontview"
    width: int = 512
    height: int = 512


@dataclass
class RandomizationConfig:
    """Per-trial domain randomization options (applies to all tasks)."""
    # Object placement
    x_range: list[float] = field(default_factory=lambda: [-0.18, 0.18])
    y_range: list[float] = field(default_factory=lambda: [-0.12, 0.12])
    rotation: bool = True          # randomize tabletop object z-rotation on each reset
    # Visual
    colors: bool = False           # randomize non-robot geom colors
    lighting: bool = False         # randomize light position and intensity
    seed: int | None = None        # fixed seed for reproducibility (None = vary each trial)


@dataclass
class SimConfig:
    task: str = "can_in_bin"
    motion_speed: float = 1.0   # 1.0 = full speed; 0.5 = half speed (more waypoints)
    camera: CameraConfig = field(default_factory=CameraConfig)
    camera_views: list[str] = field(default_factory=list)
    """If non-empty, one camera is randomly selected from this list at the start of each trial."""
    visualize: bool = False
    use_mjviewer: bool = False
    """Use robosuite's mjviewer (interactive free camera) instead of the OpenCV viewer. Only for    
    interactive debugging — mjviewer contends with the offscreen renderer during long
    blocking calls."""
    object_aliases: dict[str, str] = field(default_factory=dict)
    """Maps prompt names → simulator body names, e.g. {"red cube": "cubeA"}."""
    perception: Literal["auto", "gt", "sam3"] = "auto"
    """Perception backend: 'gt' = ground-truth sim state, 'sam3' = SAM3 service, 'auto' = SAM3 if reachable else gt."""
    grasp: Literal["pca", "graspgen"] = "pca"
    """Grasp backend: 'pca' = PCA-based top-down grasp (no external server), 'graspgen' = GraspGen 6-DOF service."""
    randomize: RandomizationConfig = field(default_factory=RandomizationConfig)


_ROBOT_IS_PIPER = os.environ.get("GUAVA_ROBOT", "Piper") == "Piper"

# Franka Panda (upstream defaults, 7 DoF)
_PANDA_JOINT_LOWER = [-2.8973, -1.7628, -2.8973, -3.0718, -2.8973, -0.0175, -2.8973]
_PANDA_JOINT_UPPER = [2.8973, 1.7628, 2.8973, -0.0698, 2.8973, 3.7525, 2.8973]
_PANDA_JOINT_REST = [0.0, -0.785, 0.0, -2.356, 0.0, 1.571, 0.785]
_PANDA_HOME = [0.0, -np.pi / 36, 0.0, -np.pi / 2 - np.pi / 3, 0.0, np.pi - 0.49, np.pi / 4]

# AgileX PiPER (6 DoF, from piper_description.urdf <limit>; the AgileX datasheet
# quotes wider limits -- see piper/LIMITS.md).
_PIPER_JOINT_LOWER = [-2.618, 0.0, -2.967, -1.745, -1.22, -2.0944]
_PIPER_JOINT_UPPER = [2.618, 3.14, 0.0, 1.745, 1.22, 2.0944]
_PIPER_JOINT_REST = [0.0, 0.5, -0.7, 0.0, 0.6, 0.0]
_PIPER_HOME = [2e-06, 1.357943, -0.692505, 9e-06, 0.992562, -1.687728]


@dataclass
class RobotConfig:
    ik_backend: str = "pybullet"
    sam3_url: str | None = "http://127.0.0.1:8114"
    sam3_debug: bool = False
    """Save SAM3 segmentation overlays to {output_dir}/debug_sam3/ for inspection."""
    bbox_debug: bool = False
    """Save segmented pointcloud and AABB as .ply to {output_dir}/debug_bbox/ for inspection."""
    motion_debug: bool = False
    """Print IK target/FK and joint-controller tracking residuals each move."""
    # Measured reality: in-band moves on the PiPER land within ~6 mm, while true
    # out-of-reach misses are 40-134 mm.  10 mm separates the two without
    # flagging every good move as a failure.
    # Joint-space convergence tolerance for `_move_to_joints` (radians).
    # Measured on the PiPER: the loop used to stop at 0.02 rad, leaving a
    # ~0.0123 rad joint residual, which projects to ~3.6 mm of TCP error on a
    # ~0.3 m moment arm -- the dominant term once IK itself is accurate to
    # 0.01 mm.  NOTE: tightening this was measured to make things WORSE
    # (0.005/200 -> 8.05 mm, 0.002/400 -> 9.08 mm, vs 3.64-7.80 mm at
    # 0.02/100), because the control loop then lingers against joint or
    # contact constraints.  Kept switchable, but 0.02/100 is the default.
    joint_tolerance_rad: float = 0.02
    joint_max_steps: int = 100
    # Pre-execution acceptance for an IK solution: reject (and re-solve) any
    # solution whose own forward kinematics misses the request by more than
    # these.  Joint limits alone are not enough -- an in-limits solution was
    # measured 317 mm off the commanded point.
    ik_pos_tolerance_m: float = 0.003
    ik_ori_tolerance_rad: float = 0.05
    # Closed-loop TCP correction: after the servo stops, re-solve from the
    # MEASURED joints and apply up to this many corrective moves.  The servo
    # alone leaves ~6-7 mm on combined moves because it stops inside a 0.02 rad
    # tolerance; tightening that tolerance caused limit cycling instead.
    # DISABLED by default: measured WORSE (dz+0.02 0.90->1.45 mm,
    # h+0.05 2.87->30.03 mm with timeout).  Extra drive near the target
    # hurts this controller, exactly like tightening the tolerance did.
    ik_correction_passes: int = 0
    ik_correction_tol_m: float = 0.001
    move_error_tolerance_m: float = 0.005 if _ROBOT_IS_PIPER else 0.010
    """A `move()` whose achieved TCP misses the request by more than this is
    reported as a failure (the arm then sets `last_move_ok = False` and
    `tools.move()` returns the measured error).  The IK/control path can miss by
    hundreds of millimetres when a target is out of reach, without raising."""
    graspgen_url: str | None = "tcp://127.0.0.1:5556"
    graspgen_config: str | None = None
    """Path to GraspGen gripper config YAML (e.g. graspgen_franka_panda.yml). Required when grasp='graspgen'."""
    graspgen_venv: str | None = None
    """Path to GraspGen .venv directory. Defaults to third_party/GraspGen/.venv."""
    graspgen_debug: bool = False
    """Save all GraspGen grasp candidates + selected grasp + point cloud as .ply to {output_dir}/debug_graspgen/."""
    graspgen_horizontal: bool = False
    """Favour GraspGen grasps whose closing axis is horizontal (both fingers at the same z).
    Good for small knobs/handles where fingers should wrap left/right rather than top/bottom."""
    graspgen_vertical: bool = False
    """Favour GraspGen grasps whose approach is top-down (good for small objects on a table)."""
    # Frame reconciliation.  robosuite reports the EEF at the MJCF `eef` body,
    # 0.097 m beyond the hand along the tool axis, but PyBullet IK solves the
    # `gripper_base` link whose origin IS the hand.  `arm.move()` adds
    # R(quat) @ tcp_offset to the commanded point, so this pulls the IK target
    # back from the pad midpoint to the flange.  Measured |eef - hand| =
    # 0.097 m; verified by move() then reading eef_pose_base().
    # Tool-centre-point offset from the MJCF `eef` body, robot-dependent.
    # PiPER: PyBullet IK solves `gripper_base` while robosuite reports `eef`
    # 0.09755 m further along the tool axis (measured), so the IK target must be
    # shifted by that amount.  Panda's `panda_grasptarget` already coincides with
    # its eef body, so its offset stays zero -- using the PiPER value there
    # shifted every Panda move by 9.7 cm and broke the baseline
    # (measured: upstream tree 3/3 success -> patched tree 0/2).
    tcp_offset: list[float] = field(
        default_factory=lambda: [0.0, 0.0, -0.0655] if _ROBOT_IS_PIPER else [0.0, 0.0, 0.0])
    # Tool reference is the retained 65.5 mm TCP. The original pad midpoint is
    # 32.05 mm farther along local +Z; grasp goal generation must convert it.
    grasp_center_offset: list[float] = field(
        default_factory=lambda: [0.0, 0.0, 0.03205] if _ROBOT_IS_PIPER else [0.0, 0.0, 0.0])
    # Usable operating band, measured on the simulation model (relative to the home TCP).
    # `None` = unlimited (the Franka Panda covers the whole tabletop).  Set for the
    # AgileX PiPER, whose arm can only work in a small volume in front of its base:
    # measured horizontal reach 0.20 m (0.25 m -> 8.9 mm miss) and vertical band
    # -0.06 m .. +0.04 m around the home TCP.  Requests outside this band are
    # PROJECTED onto it so a "lift then carry" plan degrades gracefully instead of
    # silently missing by 40-134 mm (measured: z >= 0.24 m misses by up to 134 mm).
    # NOTE: disabled by default.  Measured A/B on the PiPER: projection removed
    # every out-of-reach miss (32 -> 0) but made the TASK worse (1/2 -> 0/3),
    # because clamping z to home+0.04 stops the arm lifting a grasped object over
    # the 0.07 m bin wall -- a lift that legitimately exceeds the *empty-arm*
    # vertical band.  Keep the mechanism available (set these to enable it) but do
    # not impose it by default; the system prompt already tells the model the band.
    reach_radius_m: float | None = field(default_factory=lambda: None)
    reach_dz_min_m: float | None = field(default_factory=lambda: None)
    reach_dz_max_m: float | None = field(default_factory=lambda: None)

    max_downward_z: float | None = field(
        default_factory=lambda: 0.15 if os.environ.get("GUAVA_ROBOT", "Piper") == "Piper" else None)
    """Highest TCP height (m, robot base frame) at which the tool can still be held
    pointing straight down.  `align(position="top")` must not raise the target above
    this, or the IK/control loop misses by tens of millimetres without erroring.

    Measured closed-loop on the AgileX PiPER: the downward pose is reliable only up to
    z ~= 0.15 m (0.8 mm), and unreachable at z >= 0.20 m (>20 mm).  The Franka Panda
    reaches the whole tabletop, so the default is None whenever GUAVA_ROBOT != Piper."""
    grasp_stall_delta: float = 2e-4   # finger joint delta below which grasp stalled
    grasp_steps_per_iter: int = 10    # sim steps per gripper increment
    grasp_max_iters: int = 20
    # Arm joint limits (rad). Defaults are the Franka Panda spec — override per
    # robot when adding new arms. `joint_rest` is the null-space bias for IK.
    # Arm joint specs are ROBOT-DEPENDENT.  The PiPER is 6-DoF, the Franka Panda
    # is 7-DoF; hardcoding either breaks the other (a 6-element home fed into the
    # Panda path raises "cannot reshape array of size 6 into shape (7,)").
    # Select with the same GUAVA_ROBOT switch that picks the robot class.
    joint_lower: list[float] = field(default_factory=lambda: list(
        _PIPER_JOINT_LOWER if _ROBOT_IS_PIPER else _PANDA_JOINT_LOWER))
    joint_upper: list[float] = field(default_factory=lambda: list(
        _PIPER_JOINT_UPPER if _ROBOT_IS_PIPER else _PANDA_JOINT_UPPER))
    joint_rest: list[float] = field(default_factory=lambda: list(
        _PIPER_JOINT_REST if _ROBOT_IS_PIPER else _PANDA_JOINT_REST))
    # Home joint configuration (rad). PiPER: tool axis straight down over the
    # tabletop (FK-verified 0.0000 deg, min joint margin 0.2274 rad), see
    # piper/APPLY.md.  Panda: upstream init_qpos.
    home_joints: list[float] = field(default_factory=lambda: list(
        _PIPER_HOME if _ROBOT_IS_PIPER else _PANDA_HOME))


@dataclass
class LLMConfig:
    base_url: str = "https://openrouter.ai/api/v1"
    temperature: float = 0.7
    max_tokens: int = 2048
    model: str = "openai/gpt-5.4"
    api_key_env: str = "OPENROUTER_API_KEY"


@dataclass
class CollectionConfig:
    record_video: bool = False
    video_fps: int = 20
    model_frame: Literal["table"] = "table"
    sim: SimConfig = field(default_factory=SimConfig)
    robot: RobotConfig = field(default_factory=RobotConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    task_name: str = "Place the can in the bin."
    turn_budget: int = 20
    max_retries: int = 2
    stop_on_reward: bool = True
    """If True, end the episode as soon as reward >= 1.0 and give the VLM one
    closing turn. Set False to require the VLM to terminate itself — the episode
    then runs until it emits a text-only turn or the turn budget is exhausted."""
    total_trials: int = 100
    num_workers: int = 1
    output_dir: str = "data/collect"
