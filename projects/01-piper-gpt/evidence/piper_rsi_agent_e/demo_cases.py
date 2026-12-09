#!/usr/bin/env python3
"""Route E -- synthetic positive/negative cases for the primitive verifier.

These cases run on the REAL MuJoCo scene: real contacts, real masses/friction and
the route's real primitives (`RobotArm.move/grasp/release`).  What is scripted is
only the SCENE SETUP -- where the can and the bin sit -- exactly as a unit test
sets up its fixture.  Nothing about the controller, the gate or the thresholds is
touched, and the verifier reads physics state only.

Case list
---------
  C1 align_ok                  : reachable align -> landed, reason ok
  C2 align_never_aligned_short : (a) gate-accepted but servo stops short ->
                                 align_not_reached with the real residual;
                                 (b) out of workspace -> ik_reject
  C3 pads_close_on_each_other  : empty jaw -> grasp_pads_self_contact
  C4 wrong_object_between_pads : both pads on the SAME body, but the BIN, while the
                                 bound target is the CAN -> grasp_wrong_object
  C5 grasp_then_slip           : verified grasp, then the jaw is physically opened
                                 mid-hold -> grasp_no_signed_rise / relative slip
  C6 true_success              : verified grasp, confirmed lift, clean release
  C7 blocked_stall_not_a_grasp : both pads bite the bound BIN wall (identity and
                                 bilateral contact pass) but the heavy fixture does
                                 not rise -> grasp_no_signed_rise

Usage:  python verifier.py --demo [--seed 0] [--log LOG.jsonl]
"""
from __future__ import annotations

import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, "/home/eir/cjfrank/piper_rsi")

import viser.transforms as vtf

from verifier import Verifier, _f, _dflt


# --------------------------------------------------------------------------- #
# scene helpers (TEST-ONLY)
# --------------------------------------------------------------------------- #
def build_session(seed: int = 0, task: str = "can_in_bin", recovery: bool = False,
                  log_path=None):
    """Build the frozen env exactly the way the shared harness does."""
    for p in (os.path.abspath("."), os.path.abspath("piper")):
        if p not in sys.path:
            sys.path.insert(0, p)
    import robosuite_piper  # noqa: F401
    from guava.sim.tasks import make_env, ROBOT
    from guava.config import CollectionConfig
    from guava.robot.ik import get_ik_solver
    from guava.robot.arm import RobotArm
    cfg = CollectionConfig()
    cfg.sim.task = task
    cfg.sim.visualize = False
    cfg.sim.randomize.seed = seed
    env = make_env(cfg.sim)
    env.reset()
    ik = get_ik_solver(cfg.robot, env)
    arm = RobotArm(env, ik, cfg.robot)
    home = np.array(cfg.robot.home_joints, dtype=float)
    arm._move_to_joints(home)
    arm.init_orientation()
    if hasattr(env, "_install_finger_override"):
        env._install_finger_override()
    return cfg, env, ik, arm, home, ROBOT


class Session:
    """One env; `fresh()` re-resets and hands back a new Verifier."""

    def __init__(self, seed=0, task="can_in_bin", log_dir=None, recovery=False):
        (self.cfg, self.env, self.ik, self.arm, self.home,
         self.robot) = build_session(seed, task, recovery)
        self.seed = seed
        self.task = task
        self.log_dir = log_dir
        self.recovery = recovery
        self.n = 0

    def base_to_world(self, p):
        b = vtf.SE3(wxyz_xyz=self.env.base_wxyz_xyz())
        return np.asarray(b.apply(np.asarray(p, dtype=float)))

    def world_to_base(self, p):
        b = vtf.SE3(wxyz_xyz=self.env.base_wxyz_xyz())
        return np.asarray(b.inverse().apply(np.asarray(p, dtype=float)))

    def joint_of_body(self, body_name):
        m = self.env.rob.sim.model
        root = m.body_name2id(body_name)
        for j in range(m.njnt):
            if int(m.jnt_bodyid[j]) == root:
                return m.joint_id2name(j)
        raise KeyError("no joint whose body is %r" % body_name)

    def place_body(self, body_name, base_pos, quat=(1.0, 0.0, 0.0, 0.0)):
        """TEST-ONLY fixture: put a free body at a base-frame position, at rest."""
        m = self.env.rob.sim.model
        d = self.env.rob.sim.data
        jn = self.joint_of_body(body_name)
        jid = m.joint_name2id(jn)
        world = self.base_to_world(base_pos)
        d.set_joint_qpos(jn, np.concatenate([world, np.asarray(quat, dtype=float)]))
        dof = int(m.jnt_dofadr[jid])
        d.qvel[dof:dof + 6] = 0.0
        self.env.rob.sim.forward()
        # settle through env.step so the ARM controller keeps holding the pose
        # (a raw sim.step() with ctrl=0 would command every arm joint to zero)
        for _ in range(25):
            self.env._settle(1)
        self.env.rob.sim.forward()

    def pad_center_base(self):
        b = vtf.SE3(wxyz_xyz=self.env.base_wxyz_xyz())
        return np.asarray(b.inverse().apply(self.verifier.pad_center()))

    def fresh(self, recovery=None):
        """Reset the episode and return (verifier, home_pad_center_base)."""
        self.n += 1
        self.env.reset()
        self.arm._move_to_joints(self.home)
        self.arm.init_orientation()
        if hasattr(self.env, "_install_finger_override"):
            self.env._install_finger_override()
        self.env._gripper_fraction = 1.0
        for _ in range(40):
            self.env._settle(1)
        lp = None
        if self.log_dir:
            os.makedirs(self.log_dir, exist_ok=True)
            lp = os.path.join(self.log_dir, "case%02d_%s.jsonl" % (self.n, self.task))
        rec = bool(self.recovery if recovery is None else recovery)
        self.verifier = Verifier(self.env, self.arm, log_path=lp, recovery=rec)
        return self.verifier

    def down_quat(self):
        _, q = self.env.eef_pose_base()
        w, x, y, z = np.asarray(q, dtype=float)
        yaw = float(np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
        return np.array([0.0, np.cos(yaw / 2), np.sin(yaw / 2), 0.0])

    def can_top_base(self):
        m, d = self.env.rob.sim.model, self.env.rob.sim.data
        g = m.geom_name2id("can_g0")
        p = self.world_to_base(d.geom_xpos[g])
        half = float(m.geom_size[g][1])
        return float(p[2] + half), float(2.0 * half), float(m.geom_size[g][0])


# --------------------------------------------------------------------------- #
# cases
# --------------------------------------------------------------------------- #
def _verdict(res):
    d = res.to_dict()
    return {"primitive": d["primitive"], "hidden": d["hidden"],
            "attempt": d["attempt"], "landed": d["landed"],
            "timeout": d["timeout"], "grasp_confirmed": d["grasp_confirmed"],
            "failure_reason": d["failure_reason"],
            "achieved": d["achieved"], "text": res.to_text()}


def _touch_off(s: Session):
    """TEST-ONLY fixture: move can and bin out of the arm's working volume."""
    s.place_body("can_main", [0.62, 0.0, 0.15])
    s.place_body("bin_root", [0.66, 0.20, 0.10])


def _center_can_under_jaw(s: Session):
    """TEST-ONLY fixture: put the can exactly under the open jaw, on the table.

    Returns (target_base_xyz, can_top_base_z).
    """
    pc = s.pad_center_base()
    m = s.env.rob.sim.model
    g = m.geom_name2id("can_g0")
    half_h = float(m.geom_size[g][1])
    radius = float(m.geom_size[g][0])
    can_z = 0.050 + half_h          # table top is at base z = 0.050 on this scene
    s.place_body("can_main", [float(pc[0]), float(pc[1]), can_z])
    s.place_body("bin_root", [float(pc[0]) + 0.30, 0.20, 0.085])
    return np.array([float(pc[0]), float(pc[1]), can_z]), float(can_z + half_h), radius


def _park_bin_wall_between_pads(s: Session, pc):
    """TEST-ONLY fixture: centre a BIN WALL between the jaws.

    The wall is resolved BY NAME from the model (the `bin_wall*` geoms on the
    bound `bin_root` body); no index is hardcoded.  On the frozen bin the wall is
    10 mm thick, so centring it makes BOTH pads bite it at the same jaw gap.
    """
    m = s.env.rob.sim.model
    gb = np.asarray(m.geom_bodyid).ravel()
    aabb = np.asarray(m.geom_aabb)
    root = m.body_name2id("bin_root")
    best = None
    for g in range(m.ngeom):
        if int(gb[g]) != root:
            continue
        nm = m.geom_id2name(g) or ""
        if not nm.startswith("bin_wall") or nm.endswith("_vis"):
            continue
        # A wall mesh's ORIGIN is a corner, not its centre: take the centre of the
        # geom's own AABB instead (measured: wall centre = pos.x + 0.0025).
        cx = float(m.geom_pos[g][0]) + 0.5 * (float(aabb[g][0]) + float(aabb[g][3]))
        if best is None or abs(cx) > abs(best[0]):
            best = (cx, nm)
    if best is None:
        raise RuntimeError("no bin_wall* geom found on bin_root")
    cx, nm = best
    # Closed-loop centring: the bin settles a few mm as it lands, so measure the
    # wall's ACTUAL base-frame centre and correct.  This is fixture setup only.
    tx, residual = float(pc[0]) - cx, None
    for _ in range(4):
        s.place_body("bin_root", [tx, float(pc[1]), 0.085])
        got = _wall_centre_base_x(s, nm)
        residual = got - float(pc[0])
        if abs(residual) < 5e-4:
            break
        tx -= residual
    return nm, cx, residual


def _wall_centre_base_x(s: Session, wall_geom: str) -> float:
    """Base-frame x centre of a wall geom, from its own MuJoCo AABB."""
    m, d = s.env.rob.sim.model, s.env.rob.sim.data
    g = m.geom_name2id(wall_geom)
    a = np.asarray(m.geom_aabb)[g]
    R = d.geom_xmat[g].reshape(3, 3)
    p = np.asarray(d.geom_xpos[g])
    corners = [p + R @ np.array([x, y, z])
               for x in (a[0], a[3]) for y in (a[1], a[4]) for z in (a[2], a[5])]
    cb = np.array([s.world_to_base(c) for c in corners])
    return float(0.5 * (cb[:, 0].min() + cb[:, 0].max()))


def case_align_ok(s: Session):
    V = s.fresh()
    pc = s.pad_center_base()
    goal = [float(pc[0]), float(pc[1]), float(pc[2]) - 0.010]
    res = V.align(goal, s.down_quat(), name="clear_space")
    return {"case": "C1_align_ok",
            "expect": "landed=true, reason=ok",
            "verdict": _verdict(res)}


def case_align_unreachable(s: Session):
    """align() must NEVER report aligned when it did not reach."""
    import measure
    V = s.fresh()
    pc = s.pad_center_base()
    # (a) A target the IK gate ACCEPTS but the joint servo cannot finish: taken
    #     from the shared harness' own target grid, so this is the real frozen
    #     failure, not a synthetic one (baseline O: grid3 -> move_short, 39.416 mm,
    #     timeout=True, joint residual 0.1598 rad).
    grid = measure.reachable_targets(s.env, s.arm, 20, 0)
    gname, gtarget = grid[3]
    r1 = V.align(gtarget, None, name=gname)
    # (b) A target genuinely outside the workspace: refused by the unified gate.
    r2 = V.align([float(pc[0]) + 0.35, float(pc[1]), float(pc[2]) + 0.25],
                 s.down_quat(), name="far_target")
    v1 = _verdict(r1)
    v1["baseline_O_reference"] = {
        "target": gname, "recorded_result": "move_short", "err_mm": 39.416,
        "timeout": True, "joint_residual_rad": 0.1598}
    return {"case": "C2_align_never_reports_aligned_when_short",
            "expect": "(a) gate passes but the servo stops short -> landed=false, "
                      "reason=align_not_reached, real residual propagated; "
                      "(b) out of workspace -> landed=false, reason=ik_reject",
            "verdict": v1, "second_verdict": _verdict(r2),
            "grid_target_used": [float(x) for x in gtarget]}


def case_pads_close_on_each_other(s: Session):
    V = s.fresh()
    _touch_off(s)
    for _ in range(10):
        s.env._settle(1)
    res = V.close_gripper()
    v = _verdict(res)
    return {"case": "C3_pads_close_on_each_other",
            "expect": "grasp_confirmed=false, reason=grasp_pads_self_contact",
            "verdict": v}


def case_wrong_object_between_pads(s: Session):
    """Both pads bite the SAME body -- but it is NOT the body the caller bound.

    The scene is the C6 scene (the can centred under the jaws, which C6 shows is a
    reliable, real grasp), except that the primitive is called with the BIN bound.
    Identity is therefore violated: a real object is held, but not the requested
    one.  "Grasping the wrong object" must be a failure, not a success.
    """
    V = s.fresh()
    _center_can_under_jaw(s)
    for _ in range(10):
        s.env._settle(1)
    res = V.grasp("bin_root", lift_m=0.03)
    v = _verdict(res)
    v["bound_target"] = "bin_root (bound by the caller)"
    v["physical_object_between_pads"] = "can_main (both pads, same body)"
    return {"case": "C4_wrong_object_between_pads",
            "expect": "both pads on the SAME body, but NOT the bound target -> "
                      "grasp_confirmed=false, reason=grasp_wrong_object",
            "verdict": v}


def case_grasp_then_slip(s: Session):
    V = s.fresh()
    _center_can_under_jaw(s)
    for _ in range(10):
        s.env._settle(1)

    def slip():
        # PHYSICAL slip: the jaw is opened to a 55 mm gap while a 50 mm can is
        # held, so the can is no longer pinched and falls out during the lift.
        s.env._gripper_fraction = 0.80
        for _ in range(25):
            s.env._settle(1)

    res = V.grasp("can_main", lift_m=0.05, fault_inject=slip)
    v = _verdict(res)
    v["slip_mechanism"] = ("jaw opened to gripper_fraction=0.80 (~55 mm) while a "
                           "50 mm can was held; the can is no longer pinched")
    return {"case": "C5_grasp_then_slip",
            "expect": "grasp_confirmed=false with a rise/stability reason",
            "verdict": v}


def case_true_success(s: Session):
    V = s.fresh()
    _center_can_under_jaw(s)
    for _ in range(10):
        s.env._settle(1)
    g = V.grasp("can_main", lift_m=0.05)
    h = V.verify_hold("can_main", lift_m=0.02)
    r = V.release("can_main", retract_m=0.02)
    return {"case": "C6_true_success",
            "expect": "grasp_confirmed=true; hold confirmed; release opened and "
                      "the can stopped following",
            "verdict": _verdict(g), "hold_recheck": _verdict(h),
            "release": _verdict(r)}


def case_blocked_stall_is_not_a_grasp(s: Session):
    """A real object stops the jaws -- but the target does NOT rise with them.

    Both pads bite the SAME bound body, so the identity and bilateral-contact
    checks PASS; the composite criterion still refuses, because the bound body is
    a heavy fixture sitting on the table.  This is exactly the "the gripper
    stalled, so it must be holding something" false positive.
    """
    V = s.fresh()
    pc = s.pad_center_base()
    s.place_body("can_main", [0.62, 0.0, 0.15])
    wall, lx, resid = _park_bin_wall_between_pads(s, pc)
    for _ in range(10):
        s.env._settle(1)
    res = V.grasp("bin_root", lift_m=0.03)
    v = _verdict(res)
    v["bound_target"] = "bin_root (both pads really are on it)"
    v["physical_object_between_pads"] = (
        "bin_root via geom %s; wall centred on the jaw axis to %.2f mm"
        % (wall, 1000.0 * resid))
    return {"case": "C7_blocked_stall_is_not_a_grasp",
            "expect": "identity + bilateral contact pass, but target_dz stays ~0 "
                      "-> grasp_confirmed=false, reason=grasp_no_signed_rise",
            "verdict": v}


CASES = [case_align_ok, case_align_unreachable, case_pads_close_on_each_other,
         case_wrong_object_between_pads, case_grasp_then_slip, case_true_success,
         case_blocked_stall_is_not_a_grasp]


def run_all_cases(seed: int = 0, task: str = "can_in_bin", log_path=None,
                  recovery: bool = False, log_dir=None) -> dict:
    if log_dir is None and log_path:
        d = os.path.dirname(os.path.abspath(log_path))
        log_dir = os.path.join(d, "case_logs") if d else "case_logs"
        log_path = None   # per-case logs; avoid mixing cases in one file
    s = Session(seed=seed, task=task, log_dir=log_dir, recovery=recovery)
    out, t0 = [], time.time()
    for fn in CASES:
        t = time.time()
        try:
            rec = fn(s)
        except Exception as exc:
            rec = {"case": fn.__name__, "error": "%s: %s" % (type(exc).__name__, exc)}
        rec["elapsed_s"] = round(time.time() - t, 2)
        try:
            rec["verifier"] = s.verifier.parts.describe()
            rec["recovery_switch"] = s.verifier.recovery
            rec["memory_frozen"] = s.verifier.memory_frozen
            rec["log"] = s.verifier.log_path
        except Exception:
            pass
        out.append(rec)
    return {
        "verifier_version": __import__("verifier").VERSION,
        "robot": s.robot,
        "task": task,
        "seed": seed,
        "recovery_switch": bool(recovery),
        "gripper_anatomy": s.verifier.parts.describe(),
        "cases": out,
        "elapsed_s": round(time.time() - t0, 2),
        "scene_setup_note": (
            "C1/C2/C3/C7 use the task's own deterministic layout (the can and bin "
            "are moved OUT of the arm's volume for C3/C7).  C4/C5/C6 MOVE the can "
            "and/or bin by writing their free-joint qpos so that the route's own "
            "primitives can actually reach the target: this is a scripted sim "
            "fixture, not a controller action.  All contacts, masses, friction and "
            "gripper dynamics are the real MuJoCo ones, and the verifier reads "
            "physics state only."),
    }
