"""Panda regression: verify the shared-code changes did not break the Franka Panda.

Run on 5090 from the repo root:
    MUJOCO_GL=egl .venv-eval/bin/python -B /home/eir/cjfrank/panda_regress.py

Historically (pre-change) Panda can_in_bin scored 3/3 with reward 1.000.

Why this exists: this project changed code paths that BOTH robots share --
  * piper/robosuite_piper/piper_gripper.py::PiperGripper.format_action  (PiPER-only class)
  * robosuite .../parts/gripper/simple_grip.py  (SHARED by Panda via type: GRIP)
  * guava/sim/env.py::step / _install_finger_override / _apply_finger_target (SHARED)
  * guava/robot/ik/ik_pose.py::accept_candidate / solve_accepted (SHARED)
  * guava/robot/arm.py::move (SHARED)
So each needs an explicit Panda check, not just a PiPER check.
"""
import os, sys, numpy as np

def main():
    sys.path.insert(0, os.path.abspath("."))
    sys.path.insert(0, os.path.abspath("piper")) if os.path.isdir("piper") else None
    from guava.sim.tasks import make_env, ROBOT
    from guava.config import CollectionConfig
    from guava.robot.ik import get_ik_solver
    from guava.robot.arm import RobotArm

    cfg = CollectionConfig(); cfg.sim.task = "can_in_bin"; cfg.sim.visualize = False
    env = make_env(cfg.sim); env.reset()
    m = env.rob.sim.model; d = env.rob.sim.data
    ik = get_ik_solver(cfg.robot, env); arm = RobotArm(env, ik, cfg.robot)
    print("PGR robot            :", ROBOT)
    print("PGR dof_ids          :", len(ik._dof_ids), "arm_idx", len(ik._arm_dof_idx))
    print("PGR tcp_offset       :", cfg.robot.tcp_offset)
    # gripper actuator indices must NOT be assumed to be (6,7) on Panda
    nu = m.nu
    print("PGR nu               :", nu)

    HOME = np.array(cfg.robot.home_joints, dtype=float)
    arm._move_to_joints(HOME); arm.init_orientation()

    # (1) gripper full travel via the arm helpers (shared env.step hook applies)
    def opening():
        return float(np.sum(np.abs(np.asarray(env.gripper_qpos()))))
    arm.release(); w_open = opening()
    arm.grasp();   w_closed = opening()
    print("PGR release opening  : %.4f" % w_open)
    print("PGR grasp   opening  : %.4f" % w_closed)
    ok_travel = (w_open - w_closed) > 0.02
    print("PGR travel>20mm      :", ok_travel)

    # (2) move() must not silently claim success when short
    h = np.asarray(env.eef_pose_base()[0], dtype=float)
    r1 = arm.move([h[0] + 0.05, h[1], h[2] - 0.01])
    e1 = float(np.linalg.norm(np.asarray(env.eef_pose_base()[0]) - (h + np.array([0.05, 0.0, -0.01]))))
    print("PGR in-band move     : res=%s err=%.2fmm ok=%s" % (r1, e1 * 1000, arm.last_move_ok))
    r2 = arm.move([h[0] + 3.0, h[1], h[2]])
    print("PGR far move         : res=%s (expect non-success)" % r2)
    ok_status = (r1 == "success" and arm.last_move_ok) and (r2 != "success")
    print("PGR status semantics :", ok_status)

    print("PGR RESULT travel=%s status=%s" % (ok_travel, ok_status))
    return 0 if (ok_travel and ok_status) else 1

if __name__ == "__main__":
    raise SystemExit(main())