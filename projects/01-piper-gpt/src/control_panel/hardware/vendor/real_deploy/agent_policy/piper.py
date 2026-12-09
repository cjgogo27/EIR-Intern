"""Thin primitive adapter over existing Piper geometry/controller components.

This module never imports a task runner. A trusted station supplies camera,
scene validation, verification and checked Home services. They are NOT policy
tools, cannot be selected/replaced by policy code, and must be configured before
hardware use. Constructing the adapter does not connect or move a robot.
"""

import math
from dataclasses import dataclass

from .errors import PreExecutionRejected


@dataclass(frozen=True)
class StationServices:
    preflight: object
    observe: object
    localize: object
    reference_valid: object
    validate_scene: object
    validate_gripper: object
    verify: object
    home: object


class PiperPrimitives:
    def __init__(
        self, robot, geometry, tip_offset_m, *, services, tip_floor_mm, gripper_max_m, evidence_refs
    ):
        if not isinstance(services, StationServices):
            raise TypeError("trusted StationServices required")
        if not math.isfinite(tip_floor_mm) or not 0 < gripper_max_m <= 0.1:
            raise ValueError("invalid calibrated station limits")
        if not all(evidence_refs.get(k) for k in ("station", "calibration", "safety")):
            raise ValueError("station/calibration/safety artifact references required")
        self.robot = robot
        self.geometry = geometry
        self.tip_offset_m = tip_offset_m
        self.services = services
        self.tip_floor_mm = tip_floor_mm
        self.gripper_max_m = gripper_max_m
        self.evidence_refs = evidence_refs

    def capabilities(self):
        return {
            "backend": "piper_primitives",
            "hardware": True,
            "motion_purposes": ["free_space"],
            "gripper_max_m": self.gripper_max_m,
            "force_controlled_contact": False,
            "semantic_perception": "station-provided; unsupported targets must be reported",
            "frame": "base_link",
            "evidence_refs": self.evidence_refs,
            "continuous_execution": "existing bounded position-speed stream",
        }

    def preflight(self):
        report = dict(self.services.preflight())
        state = self.robot.read_state(require_enabled=True)
        healthy = (
            state.ctrl_mode == 1
            and state.arm_status == 0
            and state.err_code == 0
            and state.enabled
            and state.motion_status == 0
        )
        report["safety"] = bool(
            report.get("safety") is True and healthy and not self.robot.motion_inhibited_reason
        )
        return report

    def observe(self):
        return self.services.observe()

    def get_state(self):
        state = self.robot.read_state(require_enabled=False)
        value = state.as_dict()
        value["fingertip_position_m"] = [
            v / 1000 for v in self.geometry.tcp_xyz_mm(state.joints_rad, self.tip_offset_m)
        ]
        value["R_base_link6"] = self.geometry.link6_transform(state.joints_rad)[:3, :3].tolist()
        return value

    def localize(self, observation, query, camera, region):
        return self.services.localize(observation, query, camera, region)

    def reference_valid(self, reference):
        return self.services.reference_valid(reference)

    def _check_table(self, start, path):
        import numpy as np

        before = np.asarray(start, float)
        for target in path:
            target = np.asarray(target, float)
            count = max(1, math.ceil(float(np.max(abs(target - before))) / 0.005))
            for q in np.linspace(before, target, count + 1):
                transform = self.geometry.link6_transform(q.tolist())
                low = self.geometry.tcp_xyz_mm(q.tolist(), self.tip_offset_m)[
                    2
                ] - self.gripper_max_m * 500 * abs(transform[2, 1])
                if low < self.tip_floor_mm:
                    raise ValueError("full gripper envelope crosses calibrated table floor")
            before = target

    def plan_motion(self, poses, references, purpose):
        if purpose != "free_space":
            raise ValueError("contact/push/force control not commissioned at this station")
        # Keep existing IK and path geometry implementation, with explicit
        # agent-chosen poses. No box fitting, candidate selection or stage machine.
        import numpy as np

        from real_deploy.lib.box_grasp_geometry import checked_pose_path, solve_tip_pose
        from real_deploy.lib.continuous_joint_path import timed_polyline

        state = self.robot.read_state(require_enabled=True)
        start = state.joints_rad
        before = start
        path, checks = [], []
        for pose in poses:
            if set(pose) != {"position_m", "R_base_link6"}:
                raise ValueError("pose requires position_m and R_base_link6 only")
            goal = np.asarray(pose["position_m"], float) * 1000
            rotation = np.asarray(pose["R_base_link6"], float)
            q, _, _ = solve_tip_pose(self.geometry, before, goal, rotation, self.tip_offset_m)
            segment, report = checked_pose_path(
                self.geometry,
                before,
                q,
                goal,
                rotation,
                self.tip_offset_m,
                self.tip_floor_mm,
                opening_m=self.gripper_max_m,
            )
            path.extend(segment)
            checks.append(report)
            before = segment[-1]
        self._check_table(start, path)
        scene = self.services.validate_scene(start, path, references, purpose)
        if scene.get("validated") is not True:
            raise ValueError("scene/body/payload clearance not validated")
        trajectory = timed_polyline(start, path)
        return {
            "validated": True,
            "start_rad": start,
            "waypoints_rad": path,
            "trajectory": trajectory,
            "references": references,
            "purpose": purpose,
            "summary": {
                "waypoint_count": len(path),
                "duration_s": trajectory["duration_s"],
                "geometry_checks": checks,
                "scene_check": scene,
            },
        }

    def validate_plan(self, plan):
        state = self.robot.read_state(require_enabled=True)
        if max(abs(a - b) for a, b in zip(state.joints_rad, plan["start_rad"])) > 0.005:
            raise ValueError("state moved since plan validation")
        self._check_table(state.joints_rad, plan["waypoints_rad"])
        scene = self.services.validate_scene(
            state.joints_rad, plan["waypoints_rad"], plan["references"], plan["purpose"]
        )
        if scene.get("validated") is not True:
            raise ValueError("fresh scene check failed")

    def execute_motion(self, plan):
        from real_deploy.lib.continuous_joint_path import execute_stream

        def monitor(state, target):
            if math.dist(self.geometry.ee_xyz_mm(state.joints_rad), state.ee_xyz_mm) > 5:
                raise RuntimeError("URDF/feedback error exceeds existing 5 mm bound")
            if math.dist(state.ee_xyz_mm, self.geometry.ee_xyz_mm(target)) > 7:
                raise RuntimeError("tracking error exceeds existing 7 mm bound")
            self._check_table(state.joints_rad, [state.joints_rad])

        return execute_stream(self.robot, plan["trajectory"], monitor)

    def set_gripper(self, opening_m):
        try:
            checked = self.services.validate_gripper(opening_m)
            if checked.get("validated") is not True:
                raise ValueError("gripper envelope/release conditions not validated")
        except (ValueError, RuntimeError) as exc:
            # Only read-only validation belongs here. Dispatch and completion
            # exceptions must retain the conservative execution latch.
            raise PreExecutionRejected(str(exc)) from exc
        return self.robot.move_gripper(opening_m)

    def verify(self, predicate, arguments):
        return self.services.verify(predicate, arguments)

    def home(self):
        # Independently measured holding state, not an agent-provided boolean.
        held = self.verify("empty_gripper", {})
        if held.get("status") != "passed":
            raise ValueError("checked Home requires independently verified empty gripper")
        return self.services.home()


def bind_station_components(
    *,
    robot,
    geometry,
    cameras,
    T_base_top,
    T_link6_wrist,
    tip_offset_m,
    media_directory,
    tip_floor_mm,
    gripper_max_m,
    evidence_refs,
    preflight,
    reference_valid,
    validate_scene,
    validate_gripper,
    verify,
    home,
):
    """Assemble already configured components, without importing a task runner.

    Camera opening, robot connection, recorder lifetime and independent verifier
    setup remain environment-owned. No opaque callback receives agent code.
    """
    from .perception import RGBDObserver

    observer = RGBDObserver(cameras, robot, geometry, T_base_top, T_link6_wrist, media_directory)
    services = StationServices(
        preflight=preflight,
        observe=observer,
        localize=observer.localize,
        reference_valid=reference_valid,
        validate_scene=validate_scene,
        validate_gripper=validate_gripper,
        verify=verify,
        home=home,
    )
    return PiperPrimitives(
        robot,
        geometry,
        tip_offset_m,
        services=services,
        tip_floor_mm=tip_floor_mm,
        gripper_max_m=gripper_max_m,
        evidence_refs=evidence_refs,
    )
