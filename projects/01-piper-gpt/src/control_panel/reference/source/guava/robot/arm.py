from __future__ import annotations
import math
import numpy as np
import viser.transforms as vtf
from guava.config import RobotConfig
from guava.sim.env import RoboEnv


class RobotArm:
    """High-level robot arm control: move, grasp, release, rotate."""

    def __init__(self, env: RoboEnv, ik_solver, cfg: RobotConfig):
        self.env = env
        self.ik = ik_solver
        self.cfg = cfg
        self._tcp_offset = np.array(cfg.tcp_offset, dtype=np.float64)
        # Reachable-band support: heights are relative to the home TCP, which is
        # captured the first time a move happens (the arm is still at home then).
        self._home_tcp_z: float | None = None
        self._reach_band_cache: tuple[float, float] | None = None
        self.last_move_projected: bool = False
        self.last_move_status: str = "ok"
        self.last_joint_residual_rad: float = 0.0
        self.last_control: dict = {}
        self.last_grasp_diagnostics: dict = {}
        self._last_moved_to: np.ndarray | None = None
        self._last_commanded_quat: np.ndarray | None = None
        self._reference_grasp_quat = self.env.eef_pose_base()[1].copy()
        self.last_grasp_center_path = []

    # ------------------------------------------------------------------
    # Motion
    # ------------------------------------------------------------------

    def move(self, target_pos: list[float], target_quat: np.ndarray | None = None) -> str:
        """Move the EEF to target_pos (robot base frame). Orientation preserved if not given."""
        self.last_control = {}
        self.last_move_ok = False
        self.last_move_error_m = None
        self.last_move_orientation_error_deg = None
        self.last_move_projected = False
        self.last_move_status = 'not_executed'
        target = np.asarray(target_pos, dtype=np.float64)
        if target.shape != (3,):
            raise ValueError(f"target_pos must have 3 elements, got {target.shape}")

        if not np.isfinite(target).all():
            self.last_move_ok = False
            self.last_move_status = 'invalid_target'
            return self.last_move_status
        if target_quat is not None:
            q = np.asarray(target_quat, dtype=float)
            if q.shape != (4,) or not np.isfinite(q).all() or np.linalg.norm(q)<1e-9:
                self.last_move_ok = False
                self.last_move_status = 'invalid_orientation'
                return self.last_move_status
            target_quat = q / np.linalg.norm(q)

        # Project onto the robot's usable band BEFORE solving.  A compact arm such
        # as the PiPER cannot reach far above/away from its home posture, and a
        # natural "lift, then carry" plan asks for exactly those points.  Without
        # this the IK silently stops 40-134 mm short (measured) and the episode
        # burns its turn budget retrying.  Projection turns that into a reachable
        # point plus an explicit `projected` flag, so the model is told what it got.
        target_before_projection = target.copy()
        anchor, _ = self.env.eef_pose_base()
        anchor = np.asarray(anchor, dtype=np.float64)
        if self._reach_band_dz() is not None or self.cfg.reach_radius_m is not None:
            target = self._project_to_reach_band(target, anchor)
        self._last_moved_to = target.copy()
        self.last_move_projected = bool(np.linalg.norm(target - target_before_projection) > 1e-9)

        current_pos, current_quat = self.env.eef_pose_base()
        if target_quat is None:
            # Use the last explicitly commanded quaternion so the IK solver always
            # targets a known, stable orientation rather than the FK-measured one
            # (which can drift slightly from IK inaccuracy across moves).
            # Seed from FK on first use (sim is fully ready by the time move() is called).
            if self._last_commanded_quat is None:
                self._last_commanded_quat = current_quat.copy()
            quat = self._last_commanded_quat
        else:
            quat = np.asarray(target_quat, dtype=np.float64)

        # Apply TCP offset
        offset_world = vtf.SO3(wxyz=quat).as_matrix() @ self._tcp_offset
        target_with_offset = target + offset_world

        # print(f"[move] commanded target (fingertip): {target.round(4)}")
        # print(f"[move] tcp offset in world:           {offset_world.round(4)}")
        # print(f"[move] IK target (EEF body):          {target_with_offset.round(4)}")

        import os as _os
        if _os.environ.get("DUMP_IK"):
            print(f"[ik-input] target_pos={np.array(target_with_offset).round(4).tolist()}  "
                  f"target_quat={np.array(quat).round(4).tolist()}  "
                  f"seed_joints={self.env._current_joints.round(4).tolist()}", flush=True)
        # Seed IK from the MEASURED joints, not the last commanded ones: after a
        # limited or blocked move the commanded vector is an unimplementable
        # target, and seeding from it compounds the error.
        seed = np.asarray(self.env.joint_positions(), dtype=np.float64)

        # EVERY solver path (raw PyBullet, MuJoCo refinement, PyBullet fallback)
        # goes through the ONE unified gate in `solve_accepted`.  A candidate that
        # is the wrong length, non-finite, outside the real joint limits, or whose
        # MuJoCo TCP residual exceeds 1 mm / 0.5 deg is refused -- never handed to
        # the controller, and never reported as success.  The gate thresholds live
        # in IKPoseSolver.GATE_POS_TOL_M / GATE_ORI_TOL_RAD.
        # Hand the gate BOTH frames: the raw PyBullet solve needs the link goal
        # (`target + R@tcp_offset`) while the MuJoCo/PyBullet refiners score the EEF
        # body and need the bare EEF goal.  Measured: solve(T+off) -> 2.8 mm,
        # solve(T) -> 95.8 mm, refine_mujoco(T) -> 0.002 mm.
        joints, gate = self.ik.solve_accepted(target, quat, seed,
                                              target_link_pos=target_with_offset)
        self.last_ik_gate = gate
        if joints is None:
            self.last_move_error_m = None
            self.last_move_ok = False
            self.last_move_target = np.asarray(target, dtype=np.float64).copy()
            self.last_move_projected = False
            self.last_move_status = "ik_rejected:" + str(gate.get("reason"))
            print(f"  [move] IK REJECTED ({gate.get('reason')}); no candidate passed the gate. "
                  f"attempts={gate.get('attempts')}", flush=True)
            return self.last_move_status
        joints = np.asarray(joints, dtype=np.float64)
        self._last_commanded_quat = quat.copy()

        if _os.environ.get("DUMP_IK"):
            print(f"[ik-output] joints={joints.round(4).tolist()}", flush=True)
        self._move_to_joints(joints, cart_target=target)
        if _os.environ.get("DUMP_IK"):
            ap, aq = self.env.eef_pose_base()
            print(f"[ik-after] actual_pos={ap.round(4).tolist()}  actual_quat={aq.round(4).tolist()}", flush=True)

        # actual_eef, _ = self.env.eef_pose_base()
        # print(f"[move] actual EEF body after move:    {actual_eef.round(4)}")                                 
        # print(f"[move] estimated fingertip after move: {(actual_eef - offset_world).round(4)}")

        # Verify we actually got there.  The IK/control path can converge far from
        # the request (e.g. an out-of-reach target) without raising, so record the
        # miss instead of reporting success blindly.
        from scipy.spatial.transform import Rotation
        # Measure the whole pose throughout a physical 0.2 s hold. A single
        # position sample cannot confirm orientation or a sustained arrival.
        samples = []
        for _ in range(max(1, int(np.ceil(0.2 * self.env.rob.control_freq)))):
            self.env._settle(1)
            achieved, measured_quat = self.env.eef_pose_base()
            pos_error = float(np.linalg.norm(np.asarray(achieved) - target))
            orientation_error = float(np.degrees((
                Rotation.from_quat(np.asarray(measured_quat)[[1,2,3,0]]) *
                Rotation.from_quat(np.asarray(quat)[[1,2,3,0]]).inv()).magnitude()))
            samples.append({'position_m': pos_error, 'orientation_deg': orientation_error})
        self.last_move_hold = samples
        self.last_move_error_m = max(x['position_m'] for x in samples)
        self.last_move_orientation_error_deg = max(x['orientation_deg'] for x in samples)
        self.last_move_target = np.asarray(target, dtype=np.float64).copy()
        tol = float(getattr(self.cfg, "move_error_tolerance_m", 0.010))
        self.last_move_ok = bool(self.last_move_error_m <= tol and
                                self.last_move_orientation_error_deg <= 2.0)
        self.last_move_status = "ok" if self.last_move_ok else "move_short"
        if not self.last_move_ok:
            # The command did NOT land.  Reporting "success" here is what the
            # auditor flagged: the teacher (and the fine-tune data) would be told a
            # step succeeded when the arm stopped short -- measured 12.54 mm short
            # with joint_residual_rad=0.048 and torque_saturated=True.  Return an
            # explicit non-success token instead, and keep the status fields
            # self-consistent (`last_move_status` must not say "ok").
            self.last_move_status = "move_short"
            print(f"  [move] MISSED target by {self.last_move_error_m * 1000:.1f} mm "
                  f"(tolerance {tol * 1000:.1f} mm): requested {np.round(target, 4).tolist()} "
                  f"achieved {np.round(achieved, 4).tolist()}", flush=True)
            return "move_short"
        if getattr(self.cfg, "motion_debug", False):
            print(f"  [move] reached target within {self.last_move_error_m * 1000:.2f} mm", flush=True)

        return "success"

    def _reach_band_dz(self):
        """Absolute z bounds this arm can reach: home TCP height + the configured
        offsets.  Cached, and computed WITHOUT moving the arm.

        The home TCP height is captured on the first call, which happens on the
        first `move()` of an episode -- i.e. before the arm has travelled anywhere
        -- so the current TCP height is the home height.  `motion_debug` runs can
        move the arm first, in which case the home height is derived from
        `cfg.home_joints` instead.
        """
        if self._reach_band_cache is not None:
            return self._reach_band_cache
        lo, hi = self.cfg.reach_dz_min_m, self.cfg.reach_dz_max_m
        if lo is None or hi is None:
            return None
        home_z = self._home_tcp_z
        if home_z is None:
            try:
                pos, _ = self.env.eef_pose_base()
                home_z = float(np.asarray(pos, dtype=np.float64)[2])
                self._home_tcp_z = home_z
            except Exception:
                return None
        self._reach_band_cache = (float(home_z) + float(lo), float(home_z) + float(hi))
        return self._reach_band_cache

    def _project_to_reach_band(self, target: np.ndarray, anchor: np.ndarray) -> np.ndarray:
        """Clamp `target` into the arm's measured operating band around `anchor`."""
        out = np.asarray(target, dtype=np.float64).copy()
        band = self._reach_band_dz()
        if band is not None:
            out[2] = float(np.clip(out[2], band[0], band[1]))
        r_max = self.cfg.reach_radius_m
        if r_max is not None:
            delta = out[:2] - anchor[:2]
            r = float(np.linalg.norm(delta))
            if r > float(r_max) and r > 1e-9:
                out[:2] = anchor[:2] + delta * (float(r_max) / r)
        return out

    def _move_to_joints(self, target: np.ndarray, tolerance: float | None = None,
                        max_steps: int | None = None,
                        cart_target: np.ndarray | None = None) -> None:
        # Convergence is configurable because the default 0.02 rad left a
        # ~0.0123 rad residual (~3.6 mm TCP) that dominated the error budget
        # once the IK solver itself became accurate to ~0.01 mm.
        if tolerance is None:
            tolerance = float(getattr(self.cfg, "joint_tolerance_rad", 0.02))
        if max_steps is None:
            max_steps = int(getattr(self.cfg, "joint_max_steps", 100))
        # Robot-dependent arm DoF (Panda 7, PiPER 6).
        joint_target = np.asarray(target, dtype=np.float64).reshape(
            int(getattr(self.env, '_arm_dof', target.size)))
        target = joint_target
        lower, upper = np.asarray(self.cfg.joint_lower), np.asarray(self.cfg.joint_upper)
        if not np.isfinite(target).all() or np.any(target<lower) or np.any(target>upper):
            raise ValueError('Invalid or out-of-limit joint command; no motion executed')
        self.env._current_joints = target

        start = self.env.joint_positions()
        n_waypoints = max(1, int(np.ceil(1.0 / self.env.cfg.motion_speed)))

        for i in range(1, n_waypoints + 1):
            waypoint = start + (i / n_waypoints) * (target - start)
            steps = 0
            exhausted = False
            while steps < max_steps:
                current = self.env.joint_positions()
                if np.linalg.norm(current - waypoint) < tolerance:
                    break
                self.env.step(self.env.build_action(waypoint))
                steps += 1
            exhausted = exhausted or (steps >= max_steps)

        # --- closed-loop correction -------------------------------------------
        # The servo stops inside `tolerance` (0.02 rad), which on a ~0.3 m moment
        # arm is ~6 mm of TCP error -- measured 7.01 mm on a combined "inward and
        # upward" move.  Tightening the tolerance outright made things worse
        # (limit cycling), so instead re-solve from the ACTUAL joints and apply a
        # bounded number of corrective moves.  IK is accurate to ~0.01 mm, so each
        # pass removes most of the remaining error.
        if getattr(self.cfg, "ik_correction_passes", 0) and cart_target is not None:
            # NOTE: inside `_move_to_joints` the local `target` has been rebound to
            # the JOINT target, so the Cartesian goal must come from the argument.
            cart_goal = np.asarray(cart_target, dtype=np.float64).ravel()
            for _pass in range(int(self.cfg.ik_correction_passes)):
                cur, _q = self.env.eef_pose_base()
                err = cart_goal - np.asarray(cur, dtype=np.float64)
                if float(np.linalg.norm(err)) <= float(
                        getattr(self.cfg, "ik_correction_tol_m", 0.001)):
                    break
                goal = np.asarray(cur, dtype=np.float64) + err
                cq = self._last_commanded_quat
                if cq is None:
                    _, cq = self.env.eef_pose_base()
                off = vtf.SO3(wxyz=np.asarray(cq, dtype=np.float64)).as_matrix() @ self._tcp_offset
                want = goal + off
                seed2 = np.asarray(self.env.joint_positions(), dtype=np.float64)
                sol2 = None
                if hasattr(self.ik, "refine_mujoco"):
                    sol2 = self.ik.refine_mujoco(goal, np.asarray(cq, dtype=np.float64), seed2)
                if sol2 is None:
                    sol2 = self.ik.solve(want, np.asarray(cq, dtype=np.float64), seed2)
                    ok2, _i2 = self.ik.check_solution(sol2)
                    if not ok2:
                        break
                self._move_to_joints(np.asarray(sol2, dtype=np.float64))

        self.env._settle(10)

        residual = np.asarray(target, dtype=np.float64) - np.asarray(
            self.env.joint_positions(), dtype=np.float64)[:len(target)]
        self.last_joint_residual_rad = float(np.max(np.abs(residual)))
        # Distinguish WHY a move fell short instead of only reporting how much it
        # missed by.  The auditor asked for explicit control outcomes so a blocked
        # or torque-limited move is not mistaken for an accuracy problem.
        self.last_control = {
            'joint_residual_rad': self.last_joint_residual_rad,
            'timeout': bool(exhausted),
            'torque_saturated': False,
            'contact_blocked': False,
        }
        try:
            sim = self.env.rob.sim
            raw = sim.model._model
            ids = np.asarray(self.env.rob.robots[0]._ref_actuators_indexes_dict['right'], dtype=int)
            force = np.asarray(sim.data.actuator_force)[ids]
            limits = np.asarray(raw.actuator_forcerange)[ids]
            limited = np.asarray(raw.actuator_forcelimited)[ids].astype(bool)
            force_hit = bool(np.any(limited & ((force <= limits[:,0] + 1e-5) |
                                               (force >= limits[:,1] - 1e-5))))
            ctrl = np.asarray(sim.data.ctrl)[ids]
            ctrl_limits = np.asarray(raw.actuator_ctrlrange)[ids]
            ctrl_limited = np.asarray(raw.actuator_ctrllimited)[ids].astype(bool)
            ctrl_hit = bool(np.any(ctrl_limited & ((ctrl <= ctrl_limits[:,0] + 1e-5) |
                                                  (ctrl >= ctrl_limits[:,1] - 1e-5))))
            self.last_control['torque_saturated'] = force_hit or ctrl_hit
            self.last_control['actuator_force'] = force.tolist()
            self.last_control['actuator_ctrl'] = ctrl.tolist()
            contacts = []
            for c in sim.data.contact[:sim.data.ncon]:
                names = [raw.geom(int(c.geom1)).name, raw.geom(int(c.geom2)).name]
                if any(n.startswith(('robot0', 'gripper0')) for n in names):
                    contacts.append(names)
            self.last_control['robot_contacts'] = contacts
            self.last_control['contact_blocked'] = bool(
                exhausted and self.last_joint_residual_rad > tolerance and contacts)
        except Exception as exc:
            self.last_control['diagnostic_error'] = type(exc).__name__
        if self.cfg.motion_debug:
            print(f"  [ctrl] requested  joints: {target.round(3)}")
            print(f"  [ctrl] achieved   joints: {self.env.joint_positions().round(3)}")
            print(f"  [ctrl] residual (per j) : {(target - self.env.joint_positions()).round(3)}")

    # ------------------------------------------------------------------
    # Gripper
    # ------------------------------------------------------------------

    def grasp(self) -> str:
        """Close gradually and hold. Aperture obstruction alone is unconfirmed."""
        for _ in range(self.cfg.grasp_max_iters):
            self.env._gripper_fraction = max(0.0, self.env._gripper_fraction - 0.05)
            self.env._settle(self.cfg.grasp_steps_per_iter)
            if self.env._gripper_fraction <= 0.0:
                break
        self.env._settle(max(1, int(np.ceil(.2*self.env.rob.control_freq))))
        self._grasp_time_contacts = self._pad_contact_snapshot()
        return "contact_detected" if self.gripper_width() > .005 else "closed"


    def _pad_contact_snapshot(self):
        """Internal simulation audit of both pads; resolve geometry by model names."""
        m, d = self.env.rob.sim.model, self.env.rob.sim.data
        grip = self.env.rob.robots[0].gripper['right']
        sides = [set(m.geom_name2id(n) for n in grip.important_geoms[key])
                 for key in ('left_fingerpad', 'right_fingerpad')]
        touched = [set(), set()]
        for con in d.contact[:d.ncon]:
            a,b = int(con.geom1),int(con.geom2)
            for k, side in enumerate(sides):
                other = b if a in side else a if b in side else None
                if other is not None:
                    name = m.body_id2name(int(m.geom_bodyid[other]))
                    if name and not name.startswith(('gripper0','robot0')):
                        touched[k].add(name)
        return {'pad_contact':[bool(x) for x in touched],
                'pad_bodies':[sorted(x) for x in touched], 'ncon':int(d.ncon)}


    def grasp_diagnostics(self, target_body_name: str | None = None) -> dict:
        """Simulation-only physical audit; target binding is mandatory.

        Raw object state belongs in qualification evidence, never policy inputs.
        An unbound closure is not promoted to a confirmed target grasp.
        """
        out = {'target_body': target_body_name, 'grasp_confirmed': False,
               'reason':'target_not_bound', 'grasp_width_m': self.gripper_width()}
        if not target_body_name:
            self.last_grasp_diagnostics = out
            return out
        m,d = self.env.rob.sim.model,self.env.rob.sim.data
        try:
            tid = m.body_name2id(target_body_name)
            snap = self._pad_contact_snapshot()
            out.update(snap)
            out['same_target_both_pads'] = all(target_body_name in bs for bs in snap['pad_bodies'])
            if not out['same_target_both_pads']:
                out['reason'] = 'specified_target_not_on_both_pads'
            else:
                def state():
                    self.env.rob.sim.forward()
                    p = np.asarray(d.body_xpos[tid]).copy()
                    g = np.asarray(d.body_xpos[self.env._eef_idx]).copy()
                    r = np.asarray(d.body_xmat[self.env._eef_idx]).reshape(3,3)
                    return p,g,r.T@(p-g)
                t0,g0,rel0 = state()
                cur,quat = self.env.eef_pose_base()
                out['lift_status'] = self.move((cur+np.array([0,0,.035])).tolist(),quat)
                samples=[]
                for step in range(int(np.ceil(self.env.rob.control_freq*1.0))):
                    self.env._settle(1)
                    t,g,rel = state();contacts=self._pad_contact_snapshot()
                    samples.append({'target_dz_m':float(t[2]-t0[2]),
                                    'gripper_dz_m':float(g[2]-g0[2]),
                                    'relative_error_m':float(np.linalg.norm(rel-rel0)),
                                    'same_target_both_pads':all(target_body_name in bs for bs in contacts['pad_bodies'])})
                out['hold_samples'] = samples
                out['minimum_target_lift_m'] = min(x['target_dz_m'] for x in samples)
                out['maximum_relative_error_m'] = max(x['relative_error_m'] for x in samples)
                out['grasp_confirmed'] = bool(out['lift_status']=='success' and
                    out['minimum_target_lift_m']>=.030 and out['maximum_relative_error_m']<=.005 and
                    all(x['same_target_both_pads'] for x in samples))
                out['reason'] = 'confirmed' if out['grasp_confirmed'] else 'lift_or_hold_failed'
        except Exception as exc:
            out['reason']='diagnostic_error:'+type(exc).__name__+':'+str(exc)
        self.last_grasp_diagnostics = out
        return out


    def align_down(self) -> str:
        """Orient the gripper to face straight down (roll=180°, pitch=0°), preserving current yaw."""
        current_pos, current_quat = self.env.eef_pose_base()
        w, x, y, z = current_quat
        yaw = np.arctan2(2*(w*z + x*y), 1 - 2*(y*y + z*z))
        straight_down = np.array([0.0, np.cos(yaw/2), np.sin(yaw/2), 0.0])
        return self.move(current_pos.tolist(), straight_down)

    def init_orientation(self) -> None:
        """Seed the orientation reference from current FK after env.reset()."""
        _, _q = self.env.eef_pose_base()
        self._last_commanded_quat = _q.copy()
        self._reference_grasp_quat = _q.copy()
        self._home_tcp_z = None
        self._reach_band_cache = None

    def home_pose(self) -> str:
        """Move to the robot's initial home joint configuration."""
        self._move_to_joints(np.array(self.cfg.home_joints, dtype=np.float64))
        _, _q = self.env.eef_pose_base()
        self._last_commanded_quat = _q.copy()
        target = np.asarray(self.cfg.home_joints)
        residuals = []
        for _ in range(max(1, int(np.ceil(.2*self.env.rob.control_freq)))):
            self.env._settle(1)
            residuals.append(float(np.max(np.abs(self.env.joint_positions()-target))))
        self.last_home_error_rad = max(residuals)
        return "success" if self.last_home_error_rad <= self.cfg.joint_tolerance_rad else "home_not_reached"

    def release(self) -> str:
        """Open gripper gradually so the held object isn't launched by the
        spring back from a closed → fully-open jump."""
        cfg = self.cfg
        for _ in range(cfg.grasp_max_iters):
            new_frac = min(1.0, self.env._gripper_fraction + 0.05)
            self.env._gripper_fraction = new_frac
            for _ in range(cfg.grasp_steps_per_iter):
                self.env._settle(1)
            if new_frac >= 1.0:
                break
        self.env._settle(10)
        return "released"

    def rotate(self, angle_deg: float, axis: str) -> str:
        """Rotate EEF in place by angle_deg around body-frame axis (x/y/z)."""
        axis = axis.strip().lower()
        if axis not in ("x", "y", "z"):
            raise ValueError(f"axis must be x, y or z, got '{axis}'")

        current_pos, current_quat = self.env.eef_pose_base()
        half = math.radians(angle_deg) / 2.0
        v = {"x": [1, 0, 0], "y": [0, 1, 0], "z": [0, 0, 1]}[axis]
        dq = np.array([math.cos(half), math.sin(half)*v[0], math.sin(half)*v[1], math.sin(half)*v[2]])

        # Body-frame rotation: new = current * dq
        w0, x0, y0, z0 = current_quat
        w1, x1, y1, z1 = dq
        new_quat = np.array([
            w0*w1 - x0*x1 - y0*y1 - z0*z1,
            w0*x1 + x0*w1 + y0*z1 - z0*y1,
            w0*y1 - x0*z1 + y0*w1 + z0*x1,
            w0*z1 + x0*y1 - y0*x1 + z0*w1,
        ])
        new_quat /= np.linalg.norm(new_quat)
        return self.move(current_pos.tolist(), new_quat)

    # ------------------------------------------------------------------
    # State queries
    # ------------------------------------------------------------------

    def position(self) -> list[float]:
        pos, _ = self.env.eef_pose_base()
        return pos.tolist()

    def rotation(self) -> list[float]:
        _, quat = self.env.eef_pose_base()
        return quat.tolist()

    def gripper_width(self) -> float:
        indexes = self.env.rob.robots[0]._ref_gripper_joint_pos_indexes['right']
        return float(np.sum(np.abs(self.env.rob.sim.data.qpos[indexes])))

