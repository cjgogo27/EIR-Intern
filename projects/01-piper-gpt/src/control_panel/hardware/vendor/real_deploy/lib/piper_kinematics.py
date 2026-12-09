"""Standard Piper URDF geometry for checked joint-space approach planning.

The camera determines which direction to approach. This model only predicts
robot link and end-effector positions; it does not calibrate a camera.
"""
from __future__ import annotations

import math
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from real_deploy.lib.safety import SafetyConfig, SafetyGuard

URDF = Path(__file__).resolve().parents[1] / "assets" / "piper_description.urdf"


class PiperGeometry:
    def __init__(self, urdf: Path = URDF):
        root = ElementTree.parse(urdf).getroot()
        if root.attrib.get("name") != "piper":
            raise ValueError("仅支持标准 Piper URDF")
        self.origins: list[np.ndarray] = []
        self.axes: list[np.ndarray] = []
        for i in range(1, 7):
            joint = root.find(f"./joint[@name='joint{i}']")
            if joint is None:
                raise ValueError(f"缺少 joint{i}")
            origin = joint.find("origin")
            axis = joint.find("axis")
            if origin is None or axis is None:
                raise ValueError(f"joint{i} 缺少几何参数")
            transform = np.eye(4)
            transform[:3, 3] = [float(v) for v in origin.attrib["xyz"].split()]
            transform[:3, :3] = Rotation.from_euler(
                "xyz", [float(v) for v in origin.attrib["rpy"].split()]
            ).as_matrix()
            self.origins.append(transform)
            self.axes.append(np.array([float(v) for v in axis.attrib["xyz"].split()]))

    def link_xyz_mm(self, joints_rad: list[float]) -> list[list[float]]:
        if len(joints_rad) != 6 or not all(math.isfinite(v) for v in joints_rad):
            raise ValueError("需要六个有限关节角")
        transform = np.eye(4)
        points = []
        for origin, axis, angle in zip(self.origins, self.axes, joints_rad):
            rotation = np.eye(4)
            rotation[:3, :3] = Rotation.from_rotvec(axis * angle).as_matrix()
            transform = transform @ origin @ rotation
            points.append((transform[:3, 3] * 1000).tolist())
        return points

    def ee_xyz_mm(self, joints_rad: list[float]) -> list[float]:
        return self.link_xyz_mm(joints_rad)[-1]

    def solve_xyz(self, start: list[float], goal_xyz_mm: list[float]) -> tuple[list[float], float]:
        """Position IK with joints 1, 4, 6 fixed; preserve the other start angles."""
        cfg = SafetyConfig()
        indices = (1, 2, 4)
        lower = [cfg.joint_min_rad[i] for i in indices]
        upper = [cfg.joint_max_rad[i] for i in indices]
        initial = np.array([start[i] for i in indices], dtype=float)
        initial = np.minimum(np.maximum(initial, np.array(lower) + 1e-5),
                             np.array(upper) - 1e-5)
        goal = np.array(goal_xyz_mm, dtype=float)

        def residual(variables: np.ndarray) -> np.ndarray:
            q = list(start)
            for i, value in zip(indices, variables):
                q[i] = float(value)
            xyz_error = np.array(self.ee_xyz_mm(q)) - goal
            return np.r_[xyz_error, (variables - initial) * 2]

        result = least_squares(residual, initial, bounds=(lower, upper), max_nfev=300)
        target = list(start)
        for i, value in zip(indices, result.x):
            target[i] = float(value)
        error_mm = math.dist(self.ee_xyz_mm(target), goal_xyz_mm)
        if not result.success or error_mm > 3:
            raise ValueError(f"标准 Piper 位置 IK 未达到目标，残差 {error_mm:.2f} mm")
        SafetyGuard(cfg).check_joint_limits(target, cfg)
        return target, error_mm

    def plan_linear_joints(self, start: list[float], target: list[float],
                           *, max_step_rad: float = 0.09,
                           min_ee_z_mm: float = 200.0) -> list[list[float]]:
        n = max(1, math.ceil(max(abs(a-b) for a,b in zip(start,target))/max_step_rad))
        cfg = SafetyConfig()
        waypoints = []
        for k in range(1,n+1):
            alpha = k/n
            q = [a+(b-a)*alpha for a,b in zip(start,target)]
            SafetyGuard.check_joint_limits(q,cfg)
            if self.ee_xyz_mm(q)[2] < min_ee_z_mm:
                raise ValueError("候选路径末端高度低于允许的空中走廊")
            waypoints.append(q)
        return waypoints

    def link6_transform(self, joints_rad: list[float]) -> np.ndarray:
        """Base-to-link6 transform in metres from the standard Piper URDF."""
        if len(joints_rad) != 6 or not all(math.isfinite(v) for v in joints_rad):
            raise ValueError("需要六个有限关节角")
        transform = np.eye(4)
        for origin, axis, angle in zip(self.origins, self.axes, joints_rad):
            rotation = np.eye(4)
            rotation[:3, :3] = Rotation.from_rotvec(axis * angle).as_matrix()
            transform = transform @ origin @ rotation
        return transform

    def tcp_xyz_mm(self, joints_rad: list[float], link6_to_tcp_m: np.ndarray) -> list[float]:
        offset = np.asarray(link6_to_tcp_m, dtype=float)
        if offset.shape != (3,) or not np.isfinite(offset).all():
            raise ValueError("TCP 偏移必须是三个有限的米制坐标")
        transform = self.link6_transform(joints_rad)
        return ((transform[:3, :3] @ offset + transform[:3, 3]) * 1000).tolist()

    def solve_tcp_xyz(self, start: list[float], goal_xyz_mm: list[float],
                      link6_to_tcp_m: np.ndarray, *, joint_margin_rad: float = 0.) -> tuple[list[float], float]:
        """Position IK for a calibrated TCP, holding joints 1, 4 and 6 fixed."""
        cfg = SafetyConfig()
        indices = (1, 2, 4)
        if not math.isfinite(joint_margin_rad) or not 0 <= joint_margin_rad <= math.radians(5):
            raise ValueError("规划关节余量无效")
        lower = np.array([cfg.joint_min_rad[i] + joint_margin_rad for i in indices])
        upper = np.array([cfg.joint_max_rad[i] - joint_margin_rad for i in indices])
        initial = np.clip([start[i] for i in indices], lower + 1e-5, upper - 1e-5)
        goal = np.asarray(goal_xyz_mm, dtype=float)
        if goal.shape != (3,) or not np.isfinite(goal).all():
            raise ValueError("TCP 目标必须是三个有限毫米坐标")

        def residual(variables: np.ndarray) -> np.ndarray:
            q = list(start)
            for i, value in zip(indices, variables):
                q[i] = float(value)
            return np.r_[np.asarray(self.tcp_xyz_mm(q, link6_to_tcp_m)) - goal,
                         (variables - initial) * 2]

        result = least_squares(residual, initial, bounds=(lower, upper), max_nfev=300)
        target = list(start)
        for i, value in zip(indices, result.x):
            target[i] = float(value)
        error_mm = math.dist(self.tcp_xyz_mm(target, link6_to_tcp_m), goal)
        if not result.success or error_mm > 3:
            raise ValueError(f"标准 Piper TCP IK 未达到目标，残差 {error_mm:.2f} mm")
        SafetyGuard.check_joint_limits(target, cfg)
        return target, error_mm
