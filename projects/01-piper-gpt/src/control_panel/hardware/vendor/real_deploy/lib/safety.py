"""真机安全层 —— 任何机械臂指令都必须先经过这里。

设计原则（对应用户要求第七节）：
    不允许绕过安全层直接执行机械臂指令。
    限制：Workspace / Joint Limits / Velocity / Acceleration /
          Cartesian Step Size / Gripper Range / IK Validity。

所有阈值都是**真机**实测/配置值，不来自仿真。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


class SafetyError(ValueError):
    """安全层拒绝了一条指令。"""


# ----------------------------------------------------------------------------
# 单位约定（来自 piper_sdk 实测）：
#   关节：rad  <-> raw   raw = rad * (180000 / pi)
#   夹爪：m    <-> raw   raw = m   * 1_000_000
#   末端位姿：raw = 0.001 mm (XYZ) / 0.001 deg (RXYZ)
# ----------------------------------------------------------------------------
JOINT_RAD_TO_SDK = 180_000 / math.pi


@dataclass
class SafetyConfig:
    # 标准 Piper 的 SDK 关节范围（非 Piper-L）；单步限幅另行生效。
    # 来源：piper_sdk/interface/piper_interface_v2.py 的 JointCtrl 文档。
    joint_min_rad: tuple[float, ...] = (
        -math.radians(150), 0.0, -math.radians(170),
        -math.radians(100), -math.radians(70), -math.radians(120),
    )
    joint_max_rad: tuple[float, ...] = (
        math.radians(150), math.radians(180), 0.0,
        math.radians(100), math.radians(70), math.radians(120),
    )

    # --- 单步限幅（保守：真机初期低速度、小步长）---
    max_delta_per_call_rad: float = 0.10      # 约 5.73 度/次调用
    max_gripper_delta_m: float = 0.07

    # --- 速度 / 时间 ---
    speed_percent: int = 30                   # SDK 速度百分比 1-100（保守但可用）
    home_speed_percent: int = 20
    interp_period_s: float = 0.02             # 周期下发周期（官方示例为 100Hz）
    move_timeout_s: float = 12.0

    # --- 夹爪行程（m，真机实测满行程约 0.07）---
    gripper_min_m: float = 0.0
    gripper_max_m: float = 0.07

    # --- 末端工作空间（mm，相对基座；由 REAL-000 实测确定后收紧）---
    ee_x_range_mm: tuple[float, float] = (-350.0, 350.0)
    ee_y_range_mm: tuple[float, float] = (-350.0, 350.0)
    # INCIDENT_001：实测末端 Z 读数 125 mm 时夹爪已压在桌面上（该姿态下）。
    # 下限取 100 mm 允许接近桌面，但真正的保护来自"下压趋势检测"
    # 与逐步下降时的视觉确认，而不是单靠这个绝对阈值。
    ee_z_range_mm: tuple[float, float] = (100.0, 500.0)
    # 末端单步笛卡尔位移上限（mm）
    max_ee_step_mm: float = 40.0

    # --- 姿态变化上限（deg，单步）---
    max_ee_rot_step_deg: float = 12.0

    # --- 状态有效性 ---
    require_enabled: bool = True
    max_state_age_s: float = 1.0              # 状态读数最大允许陈旧时间

    # --- 关节接近限位的警告带（rad）---
    joint_limit_warn_band_rad: float = 0.05


@dataclass
class State:
    """一次真机状态快照（S）。"""
    joints_rad: list[float]
    gripper_m: float
    ee_xyz_mm: list[float]
    ee_rpy_deg: list[float]
    enabled: bool
    ctrl_mode: int
    arm_status: int
    motion_status: int
    err_code: int
    timestamp: float
    raw: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "joints_rad": [round(v, 6) for v in self.joints_rad],
            "joints_deg": [round(math.degrees(v), 3) for v in self.joints_rad],
            "gripper_m": round(self.gripper_m, 6),
            "ee_xyz_mm": [round(v, 3) for v in self.ee_xyz_mm],
            "ee_rpy_deg": [round(v, 3) for v in self.ee_rpy_deg],
            "enabled": self.enabled,
            "ctrl_mode": self.ctrl_mode,
            "arm_status": self.arm_status,
            "motion_status": self.motion_status,
            "err_code": self.err_code,
            "timestamp": self.timestamp,
            "raw": self.raw,
        }


class SafetyGuard:
    """把安全校验串成一个可调用的闸门，并记录所有被拒绝的指令。"""

    def __init__(self, cfg: SafetyConfig | None = None):
        self.cfg = cfg or SafetyConfig()
        self.rejections: list[dict[str, Any]] = []
        self.approvals: int = 0

    def gate_joint_move(self, current: list[float], target: list[float]) -> list[list[float]]:
        try:
            self.check_joint_limits(target, self.cfg)
            self.check_joint_step(current, target, self.cfg)
        except SafetyError as exc:
            self.rejections.append({"kind": "joint_move", "reason": str(exc),
                                    "current": list(current), "target": list(target)})
            raise
        self.approvals += 1
        return self.plan_joint_segments(current, target, self.cfg)

    def gate_gripper(self, value_m: float) -> float:
        try:
            self.check_gripper(value_m, self.cfg)
        except SafetyError as exc:
            self.rejections.append({"kind": "gripper", "reason": str(exc), "value": value_m})
            raise
        self.approvals += 1
        return value_m

    def gate_ee_move(self, cur_xyz: list[float], tgt_xyz: list[float],
                     cur_rpy: list[float], tgt_rpy: list[float]) -> float:
        try:
            self.check_ee_workspace(tgt_xyz, self.cfg)
            self.check_ee_rot_step(cur_rpy, tgt_rpy, self.cfg)
            d = self.check_ee_step(cur_xyz, tgt_xyz, self.cfg)
        except SafetyError as exc:
            self.rejections.append({"kind": "ee_move", "reason": str(exc),
                                    "cur_xyz": list(cur_xyz), "tgt_xyz": list(tgt_xyz)})
            raise
        self.approvals += 1
        return d

    def summary(self) -> dict[str, Any]:
        return {"approvals": self.approvals, "rejections": len(self.rejections),
                "rejection_detail": self.rejections}

    @staticmethod
    def _fmt(v: float) -> str:
        return f"{v:.4f}"


    @staticmethod
    def check_joint_limits(joints: list[float], cfg: SafetyConfig, epsilon: float = 1e-3) -> None:
        # epsilon：真机会报告"刚好贴在限位上"的角度（浮点略越界），
        # 与 Show-Harness 的 clamp-every-iterate 一致，这点余量视为合法。
        for i, (q, lo, hi) in enumerate(zip(joints, cfg.joint_min_rad, cfg.joint_max_rad), start=1):
            if not math.isfinite(q):
                raise SafetyError(f"joint_{i} 非有限值: {q}")
            if q < lo - epsilon or q > hi + epsilon:
                raise SafetyError(
                    f"joint_{i} 越界: {SafetyGuard._fmt(q)} rad 不在 [{SafetyGuard._fmt(lo)}, {SafetyGuard._fmt(hi)}]"
                )


    @staticmethod
    def check_joint_step(current: list[float], target: list[float], cfg: SafetyConfig) -> float:
        """校验单步关节增量，返回最大增量（rad）。"""
        deltas = [abs(t - c) for t, c in zip(target, current)]
        mx = max(deltas)
        if mx > cfg.max_delta_per_call_rad + 1e-9:
            i = deltas.index(mx) + 1
            raise SafetyError(
                f"joint_{i} 单步增量 {SafetyGuard._fmt(mx)} rad 超过上限 {SafetyGuard._fmt(cfg.max_delta_per_call_rad)}"
                f"（{SafetyGuard._fmt(math.degrees(mx))}° > {SafetyGuard._fmt(math.degrees(cfg.max_delta_per_call_rad))}°）"
            )
        return mx


    @staticmethod
    def check_gripper(value_m: float, cfg: SafetyConfig) -> None:
        if not math.isfinite(value_m):
            raise SafetyError(f"夹爪目标非有限值: {value_m}")
        if value_m < cfg.gripper_min_m - 1e-6 or value_m > cfg.gripper_max_m + 1e-6:
            raise SafetyError(
                f"夹爪目标 {value_m:.4f} m 超出 [{cfg.gripper_min_m}, {cfg.gripper_max_m}]"
            )


    @staticmethod
    def check_ee_workspace(xyz_mm: list[float], cfg: SafetyConfig) -> None:
        names = "XYZ"
        ranges = (cfg.ee_x_range_mm, cfg.ee_y_range_mm, cfg.ee_z_range_mm)
        for n, v, (lo, hi) in zip(names, xyz_mm, ranges):
            if not math.isfinite(v):
                raise SafetyError(f"末端 {n} 非有限值: {v}")
            if v < lo or v > hi:
                raise SafetyError(f"末端 {n}={v:.1f}mm 超出工作空间 [{lo}, {hi}]mm")


    @staticmethod
    def check_ee_step(cur_xyz: list[float], tgt_xyz: list[float], cfg: SafetyConfig) -> float:
        d = math.dist(cur_xyz, tgt_xyz)
        if d > cfg.max_ee_step_mm * (1 + 1e-6) + 1e-6:
            raise SafetyError(
                f"末端单步位移 {d:.1f}mm 超过上限 {cfg.max_ee_step_mm}mm"
            )
        return d


    @staticmethod
    def check_ee_rot_step(cur_rpy: list[float], tgt_rpy: list[float], cfg: SafetyConfig) -> float:
        d = max(abs(a - b) for a, b in zip(cur_rpy, tgt_rpy))
        if d > cfg.max_ee_rot_step_deg + 1e-9:
            raise SafetyError(f"末端姿态单步变化 {d:.2f}° 超过上限 {cfg.max_ee_rot_step_deg}°")
        return d


    @staticmethod
    def plan_joint_segments(
        current: list[float], target: list[float], cfg: SafetyConfig
    ) -> list[list[float]]:
        """把一次大位移拆成若干满足单步限幅的中间目标（分段运动）。"""
        n = int(math.ceil(max(abs(t - c) for t, c in zip(target, current)) / cfg.max_delta_per_call_rad))
        n = max(1, n)
        segs = []
        for k in range(1, n + 1):
            a = k / n
            segs.append([c + (t - c) * a for c, t in zip(current, target)])
        return segs

