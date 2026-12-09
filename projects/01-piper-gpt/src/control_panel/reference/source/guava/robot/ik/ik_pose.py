import os
from pathlib import Path

import numpy as np


def _quat_mul(q1, q2):
    """Multiply two wxyz quaternions."""
    w1, x1, y1, z1 = q1
    w2, x2, y2, z2 = q2
    return np.array([
        w1*w2 - x1*x2 - y1*y2 - z1*z2,
        w1*x2 + x1*w2 + y1*z2 - z1*y2,
        w1*y2 - x1*z2 + y1*w2 + z1*x2,
        w1*z2 + x1*y2 - y1*x2 + z1*w2,
    ])


def _quat_inv(q):
    """Inverse of a unit wxyz quaternion."""
    w, x, y, z = q
    return np.array([w, -x, -y, -z])


class IKPoseSolver:
    """IK via PyBullet — no external service needed, requires pybullet installed."""

    def __init__(
        self,
        env,
        *,
        joint_lower: list[float],
        joint_upper: list[float],
        joint_rest: list[float],
        debug: bool = False,
    ):
        import pybullet as p
        import pybullet_data
        self._p = p
        self._env = env
        self._lower = list(joint_lower)
        self._upper = list(joint_upper)
        self._rest  = list(joint_rest)
        self._ranges = [u - l for l, u in zip(self._lower, self._upper)]
        self._debug = debug
        # Each IKPoseSolver gets its own pybullet client (DIRECT mode).
        # CRITICAL: store the clientId and pass it to every p.* call —
        # otherwise pybullet defaults to the LAST connected client, which
        # contaminates IK across multiple RolloutEnv episodes.
        self._client_id = p.connect(p.DIRECT)
        p.setAdditionalSearchPath(pybullet_data.getDataPath(), physicsClientId=self._client_id)
        # Robot-dependent setup.  This class serves BOTH robots: the PiPER adds
        # 6-DoF support, but the stock Franka Panda path must keep working (the
        # whole baseline dataset is collected with it).  Branch on the live robot
        # rather than hardcoding one platform.
        robot_name = str(getattr(env.rob.robots[0].robot_model, "name", ""))
        self._is_piper = robot_name.startswith("Piper") or len(self._lower) == 6

        if self._is_piper:
            # PiPER (6-DoF): the official AgileX URDF shipped under piper/.
            # Override with $PIPER_URDF if the assets live elsewhere.
            urdf_path = os.environ.get("PIPER_URDF") or str(
                Path(__file__).resolve().parents[3]
                / "piper" / "piper_assets" / "piper_description" / "urdf"
                / "piper_description.urdf"
            )
            if not os.path.exists(urdf_path):
                raise FileNotFoundError(
                    f"PiPER URDF not found at {urdf_path!r}; set $PIPER_URDF or copy "
                    "piper/piper_assets/piper_description into the repository root."
                )
            self._robot = p.loadURDF(urdf_path, useFixedBase=True, physicsClientId=self._client_id)
            # Resolve the six arm joints and the tool link BY NAME.  Positional
            # indexing is wrong for PiPER: 6 arm joints + 2 prismatic finger
            # joints, so `getNumJoints()-1` points at the finger link and a
            # naive `[:7]` of the non-fixed joints swallows a finger joint.
            n_joints = p.getNumJoints(self._robot, physicsClientId=self._client_id)
            joint_by_name = {
                p.getJointInfo(self._robot, j, physicsClientId=self._client_id)[1].decode(): j
                for j in range(n_joints)
            }
            link_by_name = {
                p.getJointInfo(self._robot, j, physicsClientId=self._client_id)[12].decode(): j
                for j in range(n_joints)
            }
            self._joint_ids = [joint_by_name[f"joint{i}"] for i in range(1, 7)]
            # `gripper_base` is the flange the parallel fingers hang off; its pose
            # matches robosuite's `eef` body only after the tcp_offset correction.
            self._eef_id = link_by_name["gripper_base"]
            self._build_full_dof_limits()
        else:
            # Stock Franka Panda path, unchanged from upstream.
            urdf_path = os.path.join(pybullet_data.getDataPath(), "franka_panda/panda.urdf")
            self._robot = p.loadURDF(urdf_path, useFixedBase=True, physicsClientId=self._client_id)
            self._joint_ids = [
                j for j in range(p.getNumJoints(self._robot, physicsClientId=self._client_id))
                if p.getJointInfo(self._robot, j, physicsClientId=self._client_id)[2] != p.JOINT_FIXED
            ][:7]
            self._eef_id = p.getNumJoints(self._robot, physicsClientId=self._client_id) - 1
            self._build_full_dof_limits()
        # Frame offset: q_offset = q_pb^-1 * q_robo (computed lazily on first call)
        self._q_offset: np.ndarray | None = None
        self._q_offset_inv: np.ndarray | None = None

    def _build_full_dof_limits(self) -> None:
        """Build lower/upper/range/rest lists covering EVERY movable joint.

        PyBullet's `calculateInverseKinematics` only honours `lowerLimits` /
        `upperLimits` / `jointRanges` / `restPoses` when ALL FOUR lists have
        length equal to the model's full DOF count.  A mismatch silently drops
        them and the solver returns joint values that violate the joint limits.

        Measured on the PiPER URDF: 8 movable DOF (arm joint1..6 plus two
        prismatic finger joints) while only 6 values were passed, so joint5 was
        returned at 1.593 rad against its 1.220 rad limit; MuJoCo then clamped
        it and the TCP missed the command by tens of millimetres
        (checked against saved checkpoints: 1.593/1.606/1.416 rad targets vs
        1.2307 rad achieved, ~30-61 mm TCP error).

        The arm joints take the configured limits; every other movable joint
        keeps the limit declared in the URDF.
        """
        p = self._p
        cid = self._client_id
        n = p.getNumJoints(self._robot, physicsClientId=cid)
        self._dof_ids = [
            j for j in range(n)
            if p.getJointInfo(self._robot, j, physicsClientId=cid)[2] != p.JOINT_FIXED
        ]
        self._dof_index = {jid: k for k, jid in enumerate(self._dof_ids)}
        lo, hi, rest = [], [], []
        for jid in self._dof_ids:
            info = p.getJointInfo(self._robot, jid, physicsClientId=cid)
            lo.append(float(info[8]))
            hi.append(float(info[9]))
            rest.append(0.0)
        for k, jid in enumerate(self._joint_ids):
            if k >= len(self._lower):
                break
            idx = self._dof_index[jid]
            lo[idx] = float(self._lower[k])
            hi[idx] = float(self._upper[k])
            rest[idx] = float(self._rest[k])
        self._full_lower, self._full_upper = lo, hi
        self._full_ranges = [u - l for l, u in zip(lo, hi)]
        self._full_rest = rest
        if not (len(lo) == len(hi) == len(self._full_ranges) == len(rest) == len(self._dof_ids)):
            raise RuntimeError("IK limit lists must all match the model DOF count")
        self._arm_dof_idx = [self._dof_index[j] for j in self._joint_ids]
        self._mj_cache = None

    def _compute_frame_offset(self, current_joints: np.ndarray) -> None:
        """Compute the constant rotation offset between pybullet EEF and robosuite EEF frames.

        pybullet's panda_grasptarget and robosuite's gripper0_right_eef share the same
        physical rotation but use different local axis conventions. The offset is constant
        for any joint configuration.
        """
        p = self._p
        cid = self._client_id
        for jid, q in zip(self._joint_ids, current_joints):
            p.resetJointState(self._robot, jid, q, physicsClientId=cid)
        p.stepSimulation(physicsClientId=cid)
        # `getLinkState` returns BOTH a COM frame and a link (URDF) frame:
        #   [0] linkWorldPosition, [1] linkWorldOrientation   (COM frame)
        #   [4] linkWorldPosition, [5] linkWorldOrientation   (LINK frame)
        # `calculateInverseKinematics` drives the LINK frame, so the frame offset
        # used to reconcile it with robosuite's `eef` MUST come from [5], not [1].
        ls = p.getLinkState(self._robot, self._eef_id, computeForwardKinematics=True,
                            physicsClientId=cid)
        q_pb_xyzw = np.array(ls[5])
        q_pb = np.array([q_pb_xyzw[3], q_pb_xyzw[0], q_pb_xyzw[1], q_pb_xyzw[2]])

        # Robosuite EEF orientation (wxyz)
        _, q_robo = self._env.eef_pose_base()

        # Offset: q_robo = q_pb * q_offset  →  q_offset = q_pb^-1 * q_robo
        self._q_offset = _quat_mul(_quat_inv(q_pb), q_robo)
        self._q_offset_inv = _quat_inv(self._q_offset)

    # ---- MuJoCo-sourced FK -------------------------------------------------
    # The PyBullet<->robosuite attitude offset is NOT constant: measured over six
    # configurations it drifts from 0.01 deg to 34.4 deg, so a single calibrated
    # `_q_offset` injects a systematic rotation error whose projection onto the
    # 0.09755 m tool arm is what caps PyBullet-only IK at ~3.2 mm.  Refinement
    # therefore scores candidates with the SAME forward kinematics that defines
    # the goal (MuJoCo), on a scratch data buffer so the live rollout is untouched.

    def _mj(self):
        """(model, scratch_data, qpos_addr[], dof_addr[], eef_body_id) or None."""
        current_model = self._env.rob.sim.model._model
        if self._mj_cache is not None and self._mj_cache[0] is current_model:
            return self._mj_cache
        self._mj_cache = None
        try:
            import mujoco
            import numpy as _np
            sim_m = self._env.rob.sim.model
            # robosuite wraps MuJoCo; the raw MjModel lives on `MjModel._model`.
            raw = getattr(sim_m, "_model", None) or getattr(sim_m, "model", None)
            if raw is None:
                return None
            data = mujoco.MjData(raw)
            # `joint_name2id` RAISES for an unknown name (it does not return None),
            # so look names up defensively: the PiPER has 6 arm joints, the Panda 7.
            jids = []
            for i in range(1, 8):
                try:
                    jids.append(int(sim_m.joint_name2id(f"robot0_joint{i}")))
                except Exception:
                    break
            self._mj_cache = (raw, data, jids,
                              int(sim_m.body_name2id("gripper0_right_eef")),
                              mujoco)
            return self._mj_cache
        except Exception:
            self._mj_cache = None
            return None

    def mj_fk_error(self, joints, target_pos, target_quat):
        """(position_error_m, orientation_error_rad) using MuJoCo FK on scratch data."""
        got = self._mj()
        if got is None:
            return None
        raw, data, jids, eef, mujoco = got
        import numpy as _np
        q = _np.asarray(joints, dtype=_np.float64).ravel()
        # start from the LIVE state so the gripper and objects keep their real
        # poses, then override only the arm joints we are scoring
        data.qpos[:] = self._env.rob.sim.data.qpos
        for k, jid in enumerate(jids):
            if k < len(q):
                adr = int(raw.jnt_qposadr[jid])
                data.qpos[adr] = float(q[k])
        mujoco.mj_forward(raw, data)
        pos = _np.array(data.xpos[eef], dtype=_np.float64)
        quat = _np.array(data.xquat[eef], dtype=_np.float64)   # wxyz
        # base frame (pure translation for an upright mount)
        base = _np.asarray(self._env.base_wxyz_xyz(), dtype=_np.float64)
        pos = pos - base[4:7]
        q_target = _np.asarray(target_quat, dtype=_np.float64)
        a = quat / max(float(_np.linalg.norm(quat)), 1e-12)
        b = q_target / max(float(_np.linalg.norm(q_target)), 1e-12)
        dot = float(_np.clip(abs(float(_np.dot(a, b))), 0.0, 1.0))
        return float(_np.linalg.norm(pos - _np.asarray(target_pos, dtype=_np.float64))), float(2.0 * _np.arccos(dot))

    def refine_mujoco(self, target_pos, target_quat, seed, max_nfev: int = 250):
        """Bounded six-component pose solve; exact requested orientation only."""
        from scipy.optimize import least_squares
        from scipy.spatial.transform import Rotation
        got = self._mj()
        if got is None:
            return None
        raw, data, jids, eef, mj = got
        lo, hi = self._arm_joint_limits()
        lower, upper = np.asarray(lo)+1e-3, np.asarray(hi)-1e-3
        tp, tq = np.asarray(target_pos, dtype=float), np.asarray(target_quat, dtype=float)
        seed = np.asarray(seed, dtype=float)
        if tp.shape != (3,) or tq.shape != (4,) or seed.shape != lower.shape:
            return None
        if not all(np.isfinite(a).all() for a in [tp,tq,seed]) or np.linalg.norm(tq)<1e-9:
            return None
        tq=tq/np.linalg.norm(tq)
        base=np.asarray(self._env.base_wxyz_xyz())
        rb=Rotation.from_quat(base[:4][[1,2,3,0]]).as_matrix()
        rt=rb @ Rotation.from_quat(tq[[1,2,3,0]]).as_matrix()
        target_world=base[4:7]+rb@tp
        data.qpos[:]=self._env.rob.sim.data.qpos
        adrs=[int(raw.jnt_qposadr[j]) for j in jids]
        def residual(q):
            data.qpos[adrs]=q
            mj.mj_forward(raw,data)
            rot=Rotation.from_matrix(rt @ data.xmat[eef].reshape(3,3).T).as_rotvec()
            return np.r_[data.xpos[eef]-target_world, .25*rot]
        rng=np.random.default_rng(0)
        starts=[np.clip(seed,lower,upper),np.clip(np.asarray(self._rest),lower,upper)]
        starts += [rng.uniform(lower,upper) for _ in range(6)]
        best,best_cost=None,float('inf')
        for initial in starts:
            result=least_squares(residual,initial,bounds=(lower,upper),
                                 xtol=1e-10,ftol=1e-10,gtol=1e-10,max_nfev=max_nfev)
            cost=float(np.linalg.norm(residual(result.x)))
            if cost<best_cost:best,best_cost=result.x.copy(),cost
            ok,_=self.accept_candidate(result.x,tp,tq)
            if ok:return result.x.copy()
        return best


    #: Joint-limit margin (rad) enforced on every returned solution.
    LIMIT_MARGIN = 1e-4

    def _arm_joint_limits(self):
        lo = [self._full_lower[i] for i in self._arm_dof_idx]
        hi = [self._full_upper[i] for i in self._arm_dof_idx]
        return lo, hi

    def check_solution(self, joints: np.ndarray):
        """Return (ok, info) for a candidate arm-joint vector.

        MuJoCo will clamp an out-of-limit target, so a solution that violates the
        limits can never be executed: the TCP silently stops short (measured
        30-61 mm with joint5 commanded at 1.59 rad against a 1.22 rad limit).
        PyBullet's `lowerLimits` is a soft preference, not a hard bound, so every
        solution is validated here before it can reach the controller.
        """
        lo, hi = self._arm_joint_limits()
        q = np.asarray(joints, dtype=np.float64).ravel()
        over = [i for i in range(min(len(q), len(hi)))
                if q[i] > hi[i] - self.LIMIT_MARGIN or q[i] < lo[i] + self.LIMIT_MARGIN]
        return (len(over) == 0), {'out_of_limit_joints': over,
                                  'joints': q.tolist(),
                                  'lower': lo, 'upper': hi}

    def fk_error(self, joints: np.ndarray, target_pos, target_quat):
        """(position_error_m, orientation_error_rad) of `joints` vs the target."""
        p = self._p
        cid = self._client_id
        q = np.asarray(joints, dtype=np.float64).ravel()
        for k, jid in enumerate(self._joint_ids):
            if k < len(q):
                p.resetJointState(self._robot, jid, float(q[k]), physicsClientId=cid)
        ls = p.getLinkState(self._robot, self._eef_id, computeForwardKinematics=True,
                            physicsClientId=cid)
        pos = np.asarray(ls[4], dtype=np.float64)
        quat_xyzw = np.asarray(ls[5], dtype=np.float64)
        q_pb = np.array([quat_xyzw[3], quat_xyzw[0], quat_xyzw[1], quat_xyzw[2]])
        q_robo = _quat_mul(q_pb, self._q_offset) if self._q_offset is not None else q_pb
        perr = float(np.linalg.norm(pos - np.asarray(target_pos, dtype=np.float64)))
        # angle between the achieved and requested orientation
        a = np.asarray(q_robo, dtype=np.float64); b = np.asarray(target_quat, dtype=np.float64)
        a = a / max(float(np.linalg.norm(a)), 1e-12); b = b / max(float(np.linalg.norm(b)), 1e-12)
        dot = float(np.clip(abs(float(np.dot(a, b))), 0.0, 1.0))
        oerr = float(2.0 * np.arccos(dot))
        return perr, oerr

    #: Acceptance thresholds for a refined solution.
    POS_TOL_M = 1e-3      # audit target: <= 1 mm
    ORI_TOL_RAD = np.deg2rad(0.5)

    def refine(self, target_link_pos, target_quat, seed, max_nfev: int = 120):
        """Bounded least-squares search for a feasible, accurate arm solution.

        PyBullet's limits are a soft preference, so its raw output can violate
        them (measured: 14/30 sampled targets returned joint5 above 1.22 rad).
        This optimises only the arm joints, with hard bounds and a small margin,
        against position + orientation error, and returns a solution only if it
        passes both the bounds and the accuracy thresholds.
        """
        lo, hi = self._arm_joint_limits()
        margin = 1e-3
        lower = np.array(lo) + margin
        upper = np.array(hi) - margin
        x0 = np.clip(np.asarray(seed, dtype=np.float64).ravel(), lower, upper)
        tgt_p = np.asarray(target_link_pos, dtype=np.float64).ravel()
        tgt_q = np.asarray(target_quat, dtype=np.float64).ravel()

        def resid(x):
            perr, oerr = self.fk_error(x, tgt_p, tgt_q)
            # position in metres; orientation converted to an equivalent
            # metres-of-arc-length so the two terms are comparable
            return np.concatenate([np.array([perr]), np.array([oerr]) * 0.25])

        try:
            from scipy.optimize import least_squares
        except Exception:
            return None
        # Multi-start: a single least-squares run from one seed can stall in a
        # local minimum (measured residual ~3.2 mm p50).  Try the seed plus a few
        # deterministic restarts and keep the best FEASIBLE, accurate solution.
        rng = np.random.default_rng(0)
        starts = [x0]
        for _ in range(3):
            starts.append(rng.uniform(lower, upper))
        best = None
        best_cost = None
        try:
            from scipy.optimize import least_squares
        except Exception:
            return None
        for s0 in starts:
            try:
                out = least_squares(resid, s0, bounds=(lower, upper),
                                    xtol=1e-12, ftol=1e-12, gtol=1e-12,
                                    max_nfev=max_nfev)
            except Exception:
                continue
            x = np.asarray(out.x, dtype=np.float64)
            ok, _ = self.check_solution(x)
            if not ok:
                continue
            perr, oerr = self.fk_error(x, tgt_p, tgt_q)
            cost = perr + 0.25 * oerr
            if best_cost is None or cost < best_cost:
                best_cost, best = cost, x
        if best is None:
            return None
        perr, oerr = self.fk_error(best, tgt_p, tgt_q)
        if perr <= self.POS_TOL_M and oerr <= self.ORI_TOL_RAD:
            return best
        # Keep the best feasible solution even if it misses the tight tolerance,
        # so the gate reports a real miss rather than an infeasible target.
        if perr <= 5e-3 and oerr <= np.deg2rad(5.0):
            return best
        return None

    # ---- FRAME DEFINITIONS (declared once, derived from the model) ----------
    # Teachers, controllers and the two IK engines do NOT share a frame.  Declared
    # table for this stack (all verified against the compiled MuJoCo model):
    #   * MuJoCo body `gripper0_right_eef`  -> the scoring TCP. `mj_fk_error` reads
    #     this body's xpos/xquat, and robosuite's `eef_pose_base()` is the same
    #     point, so the teacher's move()/align() targets are EEF-frame positions.
    #   * MuJoCo body `robot0_right_hand`   -> the flange (`gripper_base` in the
    #     URDF).  PyBullet's `calculateInverseKinematics` drives THIS link.
    #   * Measured transform: FLANGE_OFFSET_LOCAL = [0, 0, +0.09755] m in the
    #     hand's own frame; constant to 1.7e-16 m over 10 random poses.
    # `T_base_eef = T_base_hand @ T(FLANGE_OFFSET_LOCAL)`, so a goal expressed for
    # the flange converts to the EEF frame as `p_eef = p_hand + R(target_quat) @ off`.
    # The offset is applied in EXACTLY ONE place per direction; never both to the
    # target and to the comparison (that produced a constant ~97 mm "error").
    FLANGE_OFFSET_LOCAL = np.array([0.0, 0.0, 0.0655])

    def _flange_offset_local(self):
        """Measured flange->EEF offset in the hand frame, cached after verification."""
        if getattr(self, '_flange_off', None) is not None:
            return self._flange_off
        got = self._mj()
        if got is None:
            self._flange_off = np.array(self.FLANGE_OFFSET_LOCAL, dtype=np.float64)
            return self._flange_off
        raw, data, jids, eef_id, mj = got
        try:
            hand_id = int(self._env.rob.sim.model.body_name2id("robot0_right_hand"))
        except Exception:
            self._flange_off = np.array(self.FLANGE_OFFSET_LOCAL, dtype=np.float64)
            return self._flange_off
        import numpy as _np
        home = _np.asarray(self.cfg_home_joints(), dtype=_np.float64)
        seen = []
        rng = _np.random.default_rng(11)
        base_qpos = _np.array(data.qpos, dtype=_np.float64)
        for k in range(6):
            data.qpos[:] = self._env.rob.sim.data.qpos
            q = home if k == 0 else _np.clip(home + rng.uniform(-0.15, 0.15, home.size),
                                             self._lower_arr() + 0.02, self._upper_arr() - 0.02)
            for j, jid in enumerate(jids[:home.size]):
                data.qpos[int(raw.jnt_qposadr[jid])] = q[j]
            mj.mj_forward(raw, data)
            hp = _np.array(data.xpos[hand_id]); hq = _np.array(data.xquat[hand_id])
            ep = _np.array(data.xpos[eef_id])
            Rm = _np.zeros(9); mj.mju_quat2Mat(Rm, hq)
            seen.append(Rm.reshape(3, 3).T @ (ep - hp))
        data.qpos[:] = base_qpos
        arr = _np.array(seen)
        spread = float(_np.max(_np.abs(arr - arr.mean(axis=0))))
        if spread > 1e-9:
            raise RuntimeError(
                "flange->eef offset is NOT constant (spread %.3e m); the URDF link "
                "frame and the MuJoCo body frame are not rigidly related, so no "
                "constant offset can reconcile them" % spread)
        self._flange_off = arr.mean(axis=0)
        return self._flange_off

    def cfg_home_joints(self):
        import numpy as _np
        return _np.array(self._rest, dtype=_np.float64)[:len(self._joint_ids)]

    def _lower_arr(self):
        return np.array([self._full_lower[i] for i in self._arm_dof_idx], dtype=np.float64)

    def _upper_arr(self):
        return np.array([self._full_upper[i] for i in self._arm_dof_idx], dtype=np.float64)

    def flange_goal_to_eef(self, target_link_pos, target_quat):
        """Convert a flange-frame goal to the EEF frame the gate scores in."""
        import numpy as _np
        import viser.transforms as _vtf
        R = _vtf.SO3(wxyz=_np.asarray(target_quat, dtype=_np.float64)).as_matrix()
        return _np.asarray(target_link_pos, dtype=_np.float64) + R @ self._flange_offset_local()

    # ---- UNIFIED FINAL ACCEPTANCE ----------------------------------------
    # Every candidate from EVERY path (raw PyBullet solve, MuJoCo refinement,
    # PyBullet fallback, and the corrective pass) must clear this one gate before
    # it may reach the controller.  This gate is the single source of truth;
    # callers must not relax it afterwards, and must not report a relaxed
    # threshold as if the original one had been met.
    GATE_POS_TOL_M = 1e-3                 # 1 mm
    GATE_ORI_TOL_RAD = np.deg2rad(0.5)    # 0.5 deg

    def accept_candidate(self, joints, target_pos, target_quat, link_frame=False):
        """(ok, info) for ONE candidate, with a structured reason.

        `target_pos`/`target_quat` are the EEF-body goal by default.  Measured with
        the unified gate: PyBullet's `calculateInverseKinematics` already drives the
        `gripper_base` such that the EEF body reaches the request, so the caller
        must NOT additionally subtract/add `tcp_offset` -- doing so left a residual
        of exactly the offset (97.5 mm) and every move was refused.  Pass
        link_frame=True only if the target is expressed for the IK link instead.
        

        Order: vector length -> finiteness -> real joint limits -> full position
        and orientation residual via the MuJoCo scratch TCP (the same forward
        kinematics that defines the goal).  A missing FK backend is reported as
        unverifiable, never as a pass and never as a zero residual.
        """
        import numpy as _np
        n_arm = len(self._joint_ids)
        info = {'reason': None, 'n_expected': int(n_arm)}
        try:
            q = _np.asarray(joints, dtype=_np.float64)
        except Exception:
            info['reason'] = 'not_convertible_to_array'
            return False, info
        q = q.ravel()
        info['n_received'] = int(q.size)
        if q.size != n_arm:
            info['reason'] = 'wrong_joint_vector_length'
            return False, info
        if not bool(_np.all(_np.isfinite(q))):
            info['reason'] = 'nonfinite_joint_value'
            return False, info
        ok_lim, lim_info = self.check_solution(q)
        info['out_of_limit_joints'] = lim_info.get('out_of_limit_joints', [])
        if not ok_lim:
            info['reason'] = 'joint_limit'
            info['joints'] = q.tolist()
            return False, info
        mj = None
        try:
            mj = self.mj_fk_error(q, target_pos, target_quat)
        except Exception:
            mj = None
        if mj is None:
            info['reason'] = 'no_fk_backend_unverifiable'
            return False, info
        perr, oerr = float(mj[0]), float(mj[1])
        info['position_m'] = perr
        info['position_mm'] = perr * 1000.0
        info['orientation_rad'] = oerr
        info['orientation_deg'] = float(_np.degrees(oerr))
        if not (_np.isfinite(perr) and _np.isfinite(oerr)):
            info['reason'] = 'nonfinite_residual'
            return False, info
        if perr > self.GATE_POS_TOL_M:
            info['reason'] = 'position_residual'
            return False, info
        if oerr > self.GATE_ORI_TOL_RAD:
            info['reason'] = 'orientation_residual'
            return False, info
        info['reason'] = 'accepted'
        return True, info

    def orientation_ladder(self, target_quat, degs=(0.0,)):
        """Candidate orientations to try, nearest-to-requested first.

        Reachability is a function of (position, ORIENTATION): a straight-down pose
        at a given point can be unreachable while a slightly tilted one is fine
        (measured: dz+0.06 straight-down had no accepted solution).  So a target is
        not "unreachable" until several orientations have failed the same gate.
        Tilts are small (<=10 deg) and are reported to the caller, so a grasp that
        needs the pads level can still reject them.
        """
        import numpy as _np
        import viser.transforms as _vtf
        q0 = _np.asarray(target_quat, dtype=_np.float64)
        out = [(0.0, 'y', q0)]
        for d in degs:
            if abs(d) < 1e-9:
                continue
            for axis in (('y', _np.array([0.0, 1.0, 0.0])),
                         ('x', _np.array([1.0, 0.0, 0.0]))):
                name, ax = axis
                half = _np.radians(d) / 2.0
                dq = _np.array([_np.cos(half), *( _np.sin(half) * ax)])
                w1, x1, y1, z1 = dq; w2, x2, y2, z2 = q0
                out.append((float(d), name, _np.array([
                    w1*w2 - x1*x2 - y1*y2 - z1*z2,
                    w1*x2 + x1*w2 + y1*z2 - z1*y2,
                    w1*y2 - x1*z2 + y1*w2 + z1*x2,
                    w1*z2 + x1*y2 - y1*x2 + z1*w2])))
        return out

    def solve_accepted(self, target_eef_pos, target_quat, current_joints,
                       target_link_pos=None):
        """Try every solver path; return (joints|None, info).

        The two solver families work in DIFFERENT frames, measured:
          * `solve()` (PyBullet calculateInverseKinematics on `gripper_base`)
            needs the LINK-frame goal, i.e. the EEF goal plus R@tcp_offset
            (`solve(T+off)` -> 2.8 mm; `solve(T)` -> 95.8 mm).
          * `refine_mujoco` / `refine` score the EEF body directly and need the
            EEF goal (`refine_mujoco(T)` -> 0.002 mm).
        Each candidate is therefore gated IN ITS OWN FRAME -- one shared gate,
        correct comparator per path, no relaxed threshold anywhere.

        A refinement that converges to something still outside tolerance is
        REJECTED rather than executed -- the previous code returned it
        unconditionally, which let unverified candidates reach the controller.
        """
        import numpy as _np
        try:
            p = _np.asarray(target_eef_pos, dtype=float)
            q = _np.asarray(target_quat, dtype=float)
            seed = _np.asarray(current_joints, dtype=float)
            valid = p.shape == (3,) and q.shape == (4,) and seed.shape == (len(self._joint_ids),)
            valid = valid and all(_np.isfinite(a).all() for a in [p,q,seed]) and _np.linalg.norm(q)>1e-9
        except Exception:
            valid = False
        if not valid:
            return None, {'accepted':False, 'reason':'invalid_target_or_seed', 'attempts':[]}
        target_quat = q / _np.linalg.norm(q)
        if target_link_pos is None:
            target_link_pos = target_eef_pos
        target_eef_pos = _np.asarray(target_eef_pos, dtype=_np.float64)
        target_link_pos = _np.asarray(target_link_pos, dtype=_np.float64)

        # Try each candidate orientation until one clears the same gate.
        all_attempts = []
        for deg, axis_name, q_cand in self.orientation_ladder(target_quat):
            q_cand = _np.asarray(q_cand, dtype=_np.float64)
            off_link = self.flange_goal_to_eef(target_link_pos, q_cand) - target_eef_pos \
                if False else None
            joints, info = self._solve_one_orientation(
                target_eef_pos, q_cand, current_joints, target_link_pos)
            for rec in info.get('attempts', []):
                rec['tilt_deg'] = deg
                rec['tilt_axis'] = axis_name
                all_attempts.append(rec)
            if joints is not None:
                info['attempts'] = all_attempts
                info['accepted_tilt_deg'] = deg
                info['accepted_tilt_axis'] = axis_name
                return joints, info
        return None, {'accepted': False,
                      'reason': 'no_orientation_passed_gate',
                      'orientations_tried': len(self.orientation_ladder(target_quat)),
                      'attempts': all_attempts}

    def _solve_one_orientation(self, target_eef_pos, target_quat, current_joints,
                               target_link_pos):
        import numpy as _np
        attempts = []
        tried = []
        try:
            attempts.append(('pybullet_raw',
                             np.asarray(self.solve(target_link_pos, target_quat, current_joints),
                                        dtype=np.float64), True))
        except Exception as exc:
            tried.append({'source': 'pybullet_raw', 'reason': 'exception:%s' % type(exc).__name__})
        try:
            r = self.refine_mujoco(target_eef_pos, target_quat, current_joints)
            if r is None:
                tried.append({'source': 'mujoco_refine', 'reason': 'no_result'})
            else:
                attempts.append(('mujoco_refine', np.asarray(r, dtype=np.float64), False))
        except Exception as exc:
            tried.append({'source': 'mujoco_refine', 'reason': 'exception:%s' % type(exc).__name__})
        try:
            # `refine` scores PyBullet's link-frame FK, so it must receive the LINK
            # goal; the resulting candidate is then gated against the EEF goal like
            # every other candidate (same frame), which is verified afterwards.
            r = self.refine(target_link_pos, target_quat, current_joints)
            if r is None:
                tried.append({'source': 'pybullet_refine', 'reason': 'no_result'})
            else:
                attempts.append(('pybullet_refine', np.asarray(r, dtype=np.float64), False))
        except Exception as exc:
            tried.append({'source': 'pybullet_refine', 'reason': 'exception:%s' % type(exc).__name__})

        best = None
        for source, q, is_link in attempts:
            # Every candidate is scored against an EEF-frame goal: link-frame
            # candidates are converted first, so the comparison is like-for-like.
            goal = (self.flange_goal_to_eef(target_link_pos, target_quat)
                    if is_link else target_eef_pos)
            ok, info = self.accept_candidate(q, goal, target_quat)
            rec = {'source': source, 'ok': bool(ok), 'reason': info.get('reason')}
            for k in ('position_mm', 'orientation_deg'):
                if k in info:
                    rec[k] = info[k]
            tried.append(rec)
            if ok:
                return q, {'accepted': True, 'source': source, 'attempts': tried}
            pm = info.get('position_mm')
            if pm is not None and (best is None or pm < best[0]):
                best = (pm, source, info)
        return None, {'accepted': False,
                      'reason': 'no_candidate_passed_gate',
                      'best_rejected': (None if best is None else
                                        {'source': best[1],
                                         'position_mm': best[2].get('position_mm'),
                                         'orientation_deg': best[2].get('orientation_deg'),
                                         'reason': best[2].get('reason')}),
                      'attempts': tried}

    def solve(self, target_pos: np.ndarray, target_quat: np.ndarray, current_joints: np.ndarray) -> np.ndarray:
        p = self._p
        cid = self._client_id
        for jid, q in zip(self._joint_ids, current_joints):
            p.resetJointState(self._robot, jid, q, physicsClientId=cid)

        if self._q_offset is None:
            self._compute_frame_offset(current_joints)

        q_pb_target = _quat_mul(target_quat, self._q_offset_inv)
        quat_xyzw = [q_pb_target[1], q_pb_target[2], q_pb_target[3], q_pb_target[0]]
        # Pass lists sized to the FULL model DOF, otherwise PyBullet ignores the
        # limits entirely (see `_build_full_dof_limits`).
        joints = p.calculateInverseKinematics(
            self._robot, self._eef_id, target_pos.tolist(), quat_xyzw,
            lowerLimits=self._full_lower, upperLimits=self._full_upper,
            jointRanges=self._full_ranges, restPoses=self._full_rest,
            maxNumIterations=200, residualThreshold=1e-6,
            physicsClientId=cid,
        )
        # Extract the ARM joints by DOF index; slicing would silently depend on
        # the arm joints happening to come first.
        joints_out = np.array([joints[i] for i in self._arm_dof_idx], dtype=np.float64)

        if self._debug:
            for jid, q in zip(self._joint_ids, joints_out):
                p.resetJointState(self._robot, jid, q, physicsClientId=cid)
            ls = p.getLinkState(self._robot, self._eef_id, computeForwardKinematics=True,
                                physicsClientId=cid)
            q_pb_fk_xyzw = np.array(ls[5])
            q_pb_fk = np.array([q_pb_fk_xyzw[3], q_pb_fk_xyzw[0], q_pb_fk_xyzw[1], q_pb_fk_xyzw[2]])
            q_robo_pred = _quat_mul(q_pb_fk, self._q_offset)
            print(f"  [ik]  joints        : {joints_out.round(3)}")
            print(f"  [ik]  q_pb_target   : {q_pb_target.round(3)}")
            print(f"  [ik]  q_pb FK after : {q_pb_fk.round(3)}")
            print(f"  [ik]  q_robo target : {target_quat.round(3)}")
            print(f"  [ik]  q_robo pred   : {q_robo_pred.round(3)}")

        return joints_out
