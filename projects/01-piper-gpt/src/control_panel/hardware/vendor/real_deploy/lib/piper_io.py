"""Piper feedback adapter and bounded Cartesian motion executor."""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Callable

from real_deploy.lib.safety import JOINT_RAD_TO_SDK, SafetyConfig, SafetyGuard, State


class RobotError(RuntimeError):
    pass


class PiperReal:
    def __init__(self, *, can_name: str = "can_follower",
                 sdk_factory: Callable[[str], Any] | None = None,
                 max_state_age_s: float = 1.0, log_path: Path | None = None,
                 cfg: SafetyConfig | None = None):
        self.can_name = can_name
        self._sdk_factory = sdk_factory
        self._sdk: Any | None = None
        self.max_state_age_s = max_state_age_s
        self.cfg = cfg or SafetyConfig()
        self.guard = SafetyGuard(self.cfg)
        self.log_path = Path(log_path) if log_path is not None else None
        self.last_motion_sent = False
        self.motion_inhibited_reason: str | None = None
        self._stationary_timeout_context: dict[str, Any] | None = None

    def connect(self, *, wait_s: float = 3.0) -> None:
        if self._sdk is None:
            factory = self._sdk_factory
            if factory is None:
                from piper_sdk import C_PiperInterface_V2
                factory = C_PiperInterface_V2
            self._sdk = factory(self.can_name)
            self._sdk.ConnectPort(can_init=False, piper_init=False, start_thread=True)
        self.read_state(wait_s=wait_s)

    def read_enable_vector(self) -> list[bool]:
        if self._sdk is None:
            raise RobotError("Piper 未连接")
        values = list(self._sdk.GetArmEnableStatus())
        if len(values) < 6:
            raise RobotError("六轴使能反馈不完整")
        return [bool(v) for v in values[:6]]

    def read_state(self, *, require_enabled: bool = False, wait_s: float = 1.0) -> State:
        if self._sdk is None:
            raise RobotError("Piper 未连接")
        deadline = time.monotonic() + wait_s
        while True:
            messages = (self._sdk.GetArmJointMsgs(), self._sdk.GetArmEndPoseMsgs(),
                        self._sdk.GetArmStatus(), self._sdk.GetArmGripperMsgs())
            stamps = [float(getattr(msg, "time_stamp", 0.0) or 0.0) for msg in messages]
            now = time.time()
            if all(0 < now - stamp <= self.max_state_age_s for stamp in stamps):
                break
            if time.monotonic() >= deadline:
                raise RobotError("CAN 状态缺帧或过期；拒绝使用默认零位和旧状态")
            time.sleep(0.05)
        joints_msg, pose_msg, status_msg, grip_msg = messages
        joints = [float(getattr(joints_msg.joint_state, f"joint_{i}")) / JOINT_RAD_TO_SDK
                  for i in range(1, 7)]
        pose = pose_msg.end_pose
        status = status_msg.arm_status
        enable_vector = self.read_enable_vector()
        result = State(
            joints_rad=joints,
            gripper_m=float(grip_msg.gripper_state.grippers_angle) / 1_000_000,
            ee_xyz_mm=[float(getattr(pose, axis)) / 1000 for axis in ("X_axis", "Y_axis", "Z_axis")],
            ee_rpy_deg=[float(getattr(pose, axis)) / 1000 for axis in ("RX_axis", "RY_axis", "RZ_axis")],
            enabled=all(enable_vector), ctrl_mode=int(status.ctrl_mode),
            arm_status=int(status.arm_status), motion_status=int(status.motion_status),
            err_code=int(status.err_code), timestamp=min(stamps),
            raw={"enable_vector": enable_vector, "frame_ages_s": [round(now-v, 3) for v in stamps]},
        )
        if not all(math.isfinite(v) for v in result.joints_rad + result.ee_xyz_mm + result.ee_rpy_deg):
            raise RobotError("反馈含非有限值")
        if require_enabled and not result.enabled:
            raise RobotError("六轴未全部使能")
        return result

    def wait_for_idle(self, *, timeout_s: float = 2.0) -> State:
        """Read-only settling after gripper operation; never clears a fault."""
        if not 0 < timeout_s <= 3:
            raise ValueError("空闲等待时限无效")
        deadline = time.monotonic() + timeout_s
        while True:
            state = self.read_state(require_enabled=True, wait_s=.3)
            if state.ctrl_mode != 1 or state.arm_status != 0 or state.err_code != 0:
                raise RobotError("等待夹爪后空闲时控制器异常")
            if state.motion_status == 0:
                return state
            if time.monotonic() >= deadline:
                raise RobotError("夹爪动作后未在时限内恢复到位状态")
            time.sleep(.05)

    def wait_for_stable_idle(self, *, timeout_s: float = 2.0,
                             stable_s: float = .3, target_rad=None,
                             allow_near_zero_j4: bool = False) -> dict[str, Any]:
        """Read-only continuous idle confirmation for Home paths.

        Never clears a fault, sends a hold, or reinterprets a busy state as idle.
        Distinct timestamps and bounded joint/Cartesian variation are required.
        Optional J4-only near-zero uncertainty never substitutes for real idle.
        Raw feedback is retained. Failure inhibits later motion in this connection without a controller command.
        """
        if not .25 <= stable_s <= 1 or not stable_s < timeout_s <= 3:
            raise ValueError("稳定空闲等待参数无效")
        if target_rad is not None and (len(target_rad) != 6 or
                not all(math.isfinite(v) for v in target_rad)):
            raise ValueError("稳定空闲目标必须为六个有限关节角")
        samples = []
        window = []
        started = time.monotonic()
        try:
            while time.monotonic() - started < timeout_s:
                state = self.read_state(require_enabled=True, wait_s=.3)
                sample = state.as_dict()
                samples.append(sample)
                if (not state.enabled or state.ctrl_mode != 1 or state.arm_status != 0
                        or state.err_code != 0 or state.motion_status not in (0, 1)
                        or not 0 <= time.time() - state.timestamp < .2):
                    raise RobotError("持续空闲核验发现异常或过期反馈")
                in_target = target_rad is None or max(
                    abs(a-b) for a, b in zip(state.joints_rad, target_rad)) <= .01
                if state.motion_status != 0 or not in_target:
                    window = []
                elif not window or state.timestamp > window[-1]["timestamp"]:
                    window.append(sample)
                    joint_ranges = [max(v["joints_rad"][i] for v in window) -
                                    min(v["joints_rad"][i] for v in window) for i in range(6)]
                    j4_band = math.radians(.5)
                    j4_tolerated = bool(allow_near_zero_j4
                        and (target_rad is None or abs(target_rad[3]) < 1e-9)
                        and max(abs(v["joints_rad"][3]) for v in window) <= j4_band
                        and joint_ranges[3] <= j4_band
                        and joint_ranges[3] > .0003)
                    joint_range = max(value for i, value in enumerate(joint_ranges)
                                      if not (i == 3 and j4_tolerated))
                    ee_range = max(max(v["ee_xyz_mm"][i] for v in window) -
                                   min(v["ee_xyz_mm"][i] for v in window) for i in range(3))
                    if joint_range > .0003 or ee_range > .5:
                        window = [sample]
                    elif len(window) >= 5 and window[-1]["timestamp"] - window[0]["timestamp"] >= stable_s:
                        result = {"ok": True, "command_sent": False, "after": sample,
                                  "stable_s": window[-1]["timestamp"] - window[0]["timestamp"],
                                  "samples": samples,
                                  "near_zero_j4_tolerated": j4_tolerated,
                                  "joint_ranges_rad": joint_ranges,
                                  "j4_uncertainty_limit_deg": .5 if allow_near_zero_j4 else None,
                                  "raw_feedback_preserved": True}
                        self._log({"event": "stable_idle", "time": time.time(), **result})
                        return result
                time.sleep(.05)
            raise RobotError("持续空闲核验超时：未取得连续静止且到位的真实反馈")
        except Exception as exc:
            self.motion_inhibited_reason = "持续空闲核验失败；当前连接禁止继续运动"
            self._stationary_timeout_context = None
            self._log({"event": "stable_idle_failed", "time": time.time(),
                       "command_sent": False, "error": str(exc), "samples": samples})
            raise

    def _log(self, event: dict[str, Any]) -> None:
        if self.log_path is None:
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")

    def move_ee(self, xyz_mm: list[float], *, rpy_deg: list[float] | None = None,
                gripper_m: float | None = None, speed: int = 10,
                timeout_s: float = 5.0, tolerance_mm: float = 2.0) -> dict[str, Any]:
        """Issue one bounded MOVE P target and verify actual position plus status.

        The caller supplies a task-derived target. Firmware supplies IK. A request
        never counts as successful motion until fresh controller feedback confirms it.
        """
        if self.motion_inhibited_reason:
            raise RobotError(self.motion_inhibited_reason)
        self.last_motion_sent = False
        before = self.read_state(require_enabled=True)
        if before.arm_status != 0 or before.err_code != 0 or before.motion_status != 0:
            raise RobotError("控制器异常或前一运动未到位")
        if len(xyz_mm) != 3 or not all(math.isfinite(float(v)) for v in xyz_mm):
            raise RobotError("末端目标必须是三个有限数值")
        target = [float(v) for v in xyz_mm]
        orientation = list(before.ee_rpy_deg if rpy_deg is None else rpy_deg)
        if len(orientation) != 3 or not all(math.isfinite(float(v)) for v in orientation):
            raise RobotError("末端姿态无效")
        if gripper_m is not None and abs(gripper_m - before.gripper_m) > 0.001:
            raise RobotError("夹爪变化须单独执行并验证")
        if not 1 <= speed <= 30 or not 0 < timeout_s <= 15 or tolerance_mm <= 0:
            raise RobotError("速度、超时或容差无效")
        self.guard.gate_ee_move(before.ee_xyz_mm, target, before.ee_rpy_deg, orientation)
        raw_target = [round(v * 1000) for v in target + orientation]
        started = time.monotonic()
        samples: list[dict[str, Any]] = []
        command_sent = False
        last_state: State | None = None
        try:
            while time.monotonic() - started < timeout_s:
                self._sdk.MotionCtrl_2(0x01, 0x00, speed, 0x00)
                self._sdk.EndPoseCtrl(*raw_target)
                command_sent = True
                self.last_motion_sent = True
                time.sleep(self.cfg.interp_period_s)
                state = self.read_state(require_enabled=True, wait_s=0.3)
                last_state = state
                samples.append(state.as_dict())
                if state.arm_status != 0 or state.err_code != 0:
                    raise RobotError(f"控制器异常: arm={state.arm_status}, err={state.err_code}")
                if math.dist(state.ee_xyz_mm, target) <= tolerance_mm and state.motion_status == 0:
                    result = {"ok": True, "command_sent": True,
                              "before": before.as_dict(), "after": state.as_dict(),
                              "samples": samples,
                              "elapsed_s": round(time.monotonic() - started, 3)}
                    self._log({"event": "move_ee", "time": time.time(), **result})
                    return result
            raise RobotError("运动超时：尚未同时满足位置容差和 motion_status=0")
        except Exception as exc:
            # A firmware-rejected target with zero physical motion is already
            # stopped. A quick emergency stop can change the arm posture, so
            # reserve it for faults with motion or uncertain feedback.
            rejected_without_motion = bool(
                command_sent and isinstance(exc, RobotError) and last_state is not None
                and last_state.arm_status == 4 and last_state.motion_status == 0
                and last_state.err_code == 0
                and math.dist(last_state.ee_xyz_mm, before.ee_xyz_mm) <= 2.0
                and max(abs(a - b) for a, b in
                        zip(last_state.joints_rad, before.joints_rad)) <= 0.01
            )
            emergency_stop_sent = False
            stop_error: str | None = None
            if command_sent and not rejected_without_motion:
                try:
                    self._sdk.MotionCtrl_1(0x01, 0x00, 0x00)
                    emergency_stop_sent = True
                except Exception as stop_exc:
                    stop_error = f"{type(stop_exc).__name__}: {stop_exc}"
            self._log({"event": "move_ee_failed", "time": time.time(),
                       "command_sent": command_sent, "target": target,
                       "samples": samples, "error": str(exc),
                       "rejected_without_motion": rejected_without_motion,
                       "emergency_stop_sent": emergency_stop_sent,
                       "emergency_stop_error": stop_error})
            raise

    @staticmethod
    def _settled_nonarrival(samples: list[dict[str, Any]], target: list[float],
                           tolerance_rad: float, now: float, *, allow_idle: bool = False) -> bool:
        """Identify a fresh stationary timeout; never treat it as arrival success.

        Trial 52 showed that issuing a quick stop for a stationary non-arrival
        can change posture. For this narrow case, retain the existing target
        and abort the task. A separate opt-in recovery must regain actual idle.
        Moving, stale, disabled or abnormal feedback still uses the fault stop.
        """
        if len(samples) < 20:
            return False
        last = samples[-1]
        tail = [s for s in samples if last["timestamp"] - s["timestamp"] <= 1.25]
        if (len(tail) < 20 or tail[-1]["timestamp"] - tail[0]["timestamp"] < 1.0
                or len({s["timestamp"] for s in tail}) < 20
                or not 0 <= now - last["timestamp"] < .2):
            return False
        if any(not s["enabled"] or s["ctrl_mode"] != 1 or s["arm_status"] != 0
               or s["err_code"] != 0 or s["motion_status"] not in ((0, 1) if allow_idle else (1,))
               or max(abs(a-b) for a,b in zip(s["joints_rad"],target)) > tolerance_rad
               for s in tail):
            return False
        return (all(max(s["joints_rad"][j] for s in tail) -
                    min(s["joints_rad"][j] for s in tail) <= .0003 for j in range(6))
                and all(max(s["ee_xyz_mm"][j] for s in tail) -
                        min(s["ee_xyz_mm"][j] for s in tail) <= .5 for j in range(3)))

    def move_joints(self, target_rad: list[float], *, speed: int = 8,
                    timeout_s: float = 6.0, tolerance_rad: float = 0.01) -> dict[str, Any]:
        """Send one standard Piper MOVE J target and confirm it from live feedback."""
        if self.motion_inhibited_reason:
            raise RobotError(self.motion_inhibited_reason)
        self.last_motion_sent = False
        before = self.read_state(require_enabled=True)
        if before.ctrl_mode != 1 or before.arm_status != 0 or before.err_code != 0:
            raise RobotError("控制器不是正常的 CAN 控制状态")
        # The status frame can briefly report motion after joint feedback first
        # reaches tolerance. Wait for idle feedback before sending another goal.
        if before.motion_status != 0:
            for _ in range(10):
                time.sleep(0.05)
                before = self.read_state(require_enabled=True)
                if before.ctrl_mode != 1 or before.arm_status != 0 or before.err_code != 0:
                    raise RobotError("等待空闲时控制器状态异常")
                if before.motion_status == 0:
                    break
            else:
                raise RobotError("前一运动未稳定结束")
        if len(target_rad) != 6 or not all(math.isfinite(float(q)) for q in target_rad):
            raise RobotError("关节目标必须是六个有限弧度数值")
        if not 1 <= speed <= 30 or not 0 < timeout_s <= 15 or tolerance_rad <= 0:
            raise RobotError("速度、超时或容差无效")
        target = [float(q) for q in target_rad]
        self.guard.gate_joint_move(before.joints_rad, target)
        raw_target = [round(q * JOINT_RAD_TO_SDK) for q in target]
        started = time.monotonic()
        samples: list[dict[str, Any]] = []
        command_sent = False
        arrival_timed_out = False
        last_state: State | None = None
        try:
            while time.monotonic() - started < timeout_s:
                self._sdk.MotionCtrl_2(0x01, 0x01, speed, 0x00)
                self._sdk.JointCtrl(*raw_target)
                command_sent = True
                self.last_motion_sent = True
                time.sleep(self.cfg.interp_period_s)
                state = self.read_state(require_enabled=True, wait_s=0.3)
                last_state = state
                samples.append(state.as_dict())
                if state.arm_status != 0 or state.err_code != 0:
                    raise RobotError(f"控制器异常: arm={state.arm_status}, err={state.err_code}")
                if (max(abs(a - b) for a, b in zip(state.joints_rad, target))
                        <= tolerance_rad and state.motion_status == 0):
                    time.sleep(0.05)
                    settled = self.read_state(require_enabled=True, wait_s=0.3)
                    samples.append(settled.as_dict())
                    last_state = settled
                    if settled.arm_status != 0 or settled.err_code != 0:
                        raise RobotError(f"控制器异常: arm={settled.arm_status}, err={settled.err_code}")
                    if (settled.motion_status != 0 or
                            max(abs(a - b) for a, b in zip(settled.joints_rad, target))
                            > tolerance_rad):
                        continue
                    state = settled
                    result = {"ok": True, "command_sent": True,
                              "before": before.as_dict(), "after": state.as_dict(),
                              "samples": samples,
                              "elapsed_s": round(time.monotonic() - started, 3)}
                    self._log({"event": "move_joints", "time": time.time(), **result})
                    return result
            arrival_timed_out = True
            raise RobotError("关节运动超时：未同时满足角度容差和 motion_status=0")
        except Exception as exc:
            rejected_without_motion = bool(
                command_sent and isinstance(exc, RobotError) and last_state is not None
                and last_state.arm_status == 4 and last_state.motion_status == 0
                and last_state.err_code == 0
                and math.dist(last_state.ee_xyz_mm, before.ee_xyz_mm) <= 2.0
                and max(abs(a - b) for a, b in
                        zip(last_state.joints_rad, before.joints_rad)) <= 0.01
            )
            settled_nonarrival = bool(arrival_timed_out and self._settled_nonarrival(
                samples, target, tolerance_rad, time.time()))
            if settled_nonarrival:
                self.motion_inhibited_reason = "到位标志超时且反馈静止：须重新核验并恢复真实到位状态后才能运动"
                self._stationary_timeout_context = {"target_rad": target, "tolerance_rad": tolerance_rad}
            emergency_stop_sent = False
            stop_error: str | None = None
            if command_sent and not rejected_without_motion and not settled_nonarrival:
                try:
                    self._sdk.MotionCtrl_1(0x01, 0x00, 0x00)
                    emergency_stop_sent = True
                except Exception as stop_exc:
                    stop_error = f"{type(stop_exc).__name__}: {stop_exc}"
            self._log({"event": "move_joints_failed", "time": time.time(),
                       "command_sent": command_sent, "target_rad": target,
                       "samples": samples, "error": str(exc),
                       "rejected_without_motion": rejected_without_motion,
                       "settled_nonarrival": settled_nonarrival,
                       "stop_disposition": ("abort_keep_existing_target" if settled_nonarrival
                                            else "existing_fault_stop_rules"),
                       "emergency_stop_sent": emergency_stop_sent,
                       "emergency_stop_error": stop_error})
            raise

    def reconcile_stationary_target(self) -> dict[str, Any]:
        """Recovery-only hold at measured joints after a same-connection stable timeout.

        Does not clear hardware faults or reinterpret a busy flag as arrival.
        Normal joint motion remains inhibited until two fresh idle samples.
        """
        context = self._stationary_timeout_context
        if context is None or not self.motion_inhibited_reason:
            raise RobotError("没有本次连接的稳定未到位超时依据")
        samples = []
        started = time.monotonic()
        while time.monotonic() - started < 1.3:
            samples.append(self.read_state(require_enabled=True, wait_s=.3).as_dict())
            time.sleep(.05)
        if not self._settled_nonarrival(samples, context["target_rad"],
                                       context["tolerance_rad"], time.time(), allow_idle=True):
            raise RobotError("恢复前反馈未通过新鲜、使能、无故障及持续静止核验")
        reference = samples[-1]
        target = list(reference["joints_rad"])
        self.guard.gate_joint_move(target, target)
        raw_target = [round(q * JOINT_RAD_TO_SDK) for q in target]
        confirmed = 0
        last_idle_stamp = None
        command_sent = False
        hold_samples = []
        try:
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                state = self.read_state(require_enabled=True, wait_s=.3)
                if (state.ctrl_mode != 1 or state.arm_status != 0 or state.err_code != 0
                        or not 0 <= time.time()-state.timestamp < .2):
                    raise RobotError("保持目标恢复时反馈异常或过期")
                if (max(abs(a-b) for a,b in zip(state.joints_rad,target)) > .003
                        or math.dist(state.ee_xyz_mm, reference["ee_xyz_mm"]) > 1.):
                    raise RobotError("保持目标恢复时姿态变化超限")
                hold_samples.append(state.as_dict())
                if state.motion_status == 0:
                    if last_idle_stamp is None or state.timestamp > last_idle_stamp:
                        confirmed += 1
                        last_idle_stamp = state.timestamp
                    if confirmed >= 2:
                        self.motion_inhibited_reason = None
                        self._stationary_timeout_context = None
                        result = {"ok": True, "command_sent": command_sent,
                                  "method": "measured-position hold or already idle, followed by two fresh idle samples",
                                  "before": reference, "after": state.as_dict(),
                                  "target_rad": target, "samples": hold_samples}
                        self._log({"event": "stationary_recovery_hold", **result})
                        return result
                else:
                    confirmed = 0
                    last_idle_stamp = None
                if not command_sent and state.motion_status == 1:
                    self._sdk.MotionCtrl_2(0x01, 0x01, 5, 0x00)
                    self._sdk.JointCtrl(*raw_target)
                    command_sent = True
                time.sleep(.05)
            raise RobotError("保持当前位置后控制器仍未报告到位，禁止继续回零")
        except Exception as exc:
            self._log({"event": "stationary_recovery_hold", "ok": False,
                       "command_sent": command_sent, "target_rad": target,
                       "samples": hold_samples, "error": str(exc)})
            raise

    def move_gripper(self, target_m: float, *, effort_raw: int = 1000,
                     timeout_s: float = 4.0, tolerance_m: float = 0.003) -> dict[str, Any]:
        """Command Piper gripper and verify measured opening, without claiming a grasp.

        ``gripper_angle`` is 0.001 mm in the local official SDK. Contact may
        leave a nonzero opening; it is reported as possible contact only and
        requires independent lift/vision verification to count as a grasp.
        """
        if self.motion_inhibited_reason:
            raise RobotError(self.motion_inhibited_reason)
        self.last_motion_sent = False
        before = self.read_state(require_enabled=True)
        if before.ctrl_mode != 1 or before.arm_status != 0 or before.err_code != 0:
            raise RobotError("夹爪控制前 Piper 不在正常 CAN 状态")
        if before.motion_status != 0:
            raise RobotError("机械臂仍在运动，拒绝夹爪指令")
        target = self.guard.gate_gripper(float(target_m))
        if abs(target - before.gripper_m) > self.cfg.max_gripper_delta_m + 1e-6:
            raise RobotError("夹爪单步行程超限")
        if not isinstance(effort_raw, int) or not 100 <= effort_raw <= 2000:
            raise RobotError("夹爪力矩参数无效")
        if not 0 < timeout_s <= 8 or tolerance_m <= 0:
            raise RobotError("夹爪超时或容差无效")
        raw_target = round(target * 1_000_000)
        started = time.monotonic()
        samples: list[dict[str, Any]] = []
        last_positions: list[float] = []
        command_sent = False
        while time.monotonic() - started < timeout_s:
            grip = self._sdk.GetArmGripperMsgs().gripper_state
            status = int(grip.status_code)
            if status & 0x3F:
                raise RobotError(f"夹爪反馈故障位: 0x{status:02X}")
            self._sdk.GripperCtrl(raw_target, effort_raw, 0x01, 0x00)
            command_sent = True
            self.last_motion_sent = True
            time.sleep(self.cfg.interp_period_s)
            state = self.read_state(require_enabled=True, wait_s=0.3)
            grip = self._sdk.GetArmGripperMsgs().gripper_state
            status = int(grip.status_code)
            sample = {"state": state.as_dict(), "gripper_effort_raw": int(grip.grippers_effort),
                      "gripper_status_code": status}
            samples.append(sample)
            last_positions.append(state.gripper_m)
            last_positions = last_positions[-8:]
            if state.arm_status != 0 or state.err_code != 0 or status & 0x3F:
                raise RobotError("夹爪运动中控制器状态异常")
            if abs(state.gripper_m - target) <= tolerance_m:
                after = self.read_state(require_enabled=True, wait_s=0.3)
                result = {"ok": True, "command_sent": True,
                          "target_m": target, "before": before.as_dict(),
                          "after": after.as_dict(), "gripper_effort_raw": int(grip.grippers_effort),
                          "contact_possible": False,
                          "elapsed_s": round(time.monotonic() - started, 3),
                          "samples": samples}
                self._log({"event": "move_gripper", "time": time.time(), **result})
                return result
            if (target < before.gripper_m and time.monotonic() - started >= 0.6
                    and len(last_positions) == 8 and
                    max(last_positions) - min(last_positions) <= 0.0005 and
                    state.gripper_m > target + tolerance_m and
                    abs(int(grip.grippers_effort)) >= 100):
                result = {"ok": True, "command_sent": True,
                          "target_m": target, "before": before.as_dict(),
                          "after": state.as_dict(), "gripper_effort_raw": int(grip.grippers_effort),
                          "contact_possible": True, "grasp_confirmed": False,
                          "elapsed_s": round(time.monotonic() - started, 3),
                          "samples": samples}
                self._log({"event": "move_gripper", "time": time.time(), **result})
                return result
        self._log({"event": "move_gripper_timeout", "time": time.time(),
                   "command_sent": command_sent, "target_m": target,
                   "samples": samples})
        raise RobotError("夹爪未在时限内达到目标开度或稳定接触状态")
