"""Derive auditable RGB-D research artifacts from one completed real trial."""
from __future__ import annotations

import json
import math
from pathlib import Path

import cv2
import numpy as np

from real_deploy.lib.percept import _clean, _red_mask, _yellow_mask
from real_deploy.lib.piper_kinematics import PiperGeometry


def put(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _depth_quality(root: Path, tag: str, role: str, detection):
    if not detection:
        return {"tag": tag, "role": role, "detected": False}
    recorded = detection.get("depth_quality")
    if recorded is not None:
        return {**recorded, "tag": tag, "role": role, "detected": True,
                "depth_available": recorded.get("valid_depth_pixels", 0) > 0,
                "method": "quality recorded by runtime using the actual object segmentation",
                "source": "execution/calibrated_trial.json"}
    folder = root / "execution/images"
    color = cv2.imread(str(folder / f"{tag}_{role}.jpg"))
    depth = cv2.imread(str(folder / f"{tag}_{role}_depth_u16.png"), cv2.IMREAD_UNCHANGED)
    metadata = read(folder / f"{tag}_{role}_rgbd.json")
    if color is None or depth is None or not metadata:
        return {"tag": tag, "role": role, "detected": True,
                "depth_available": False, "reason": "RGB-D snapshot unavailable"}
    x, y, w, h = detection["bbox"]
    mask = _clean((_yellow_mask if detection.get("label", "yellow_cube") == "yellow_cube"
                   else _red_mask)(color))[y:y+h, x:x+w] > 0
    values = depth[y:y+h, x:x+w][mask]
    valid = values[values > 0]
    scale = metadata["scale_mm"] / 1000
    return {"tag": tag, "role": role, "detected": True,
            "depth_available": bool(len(valid)), "segmentation_pixels": int(len(values)),
            "valid_depth_pixels": int(len(valid)),
            "valid_depth_ratio": round(len(valid)/max(1, len(values)), 4),
            "depth_m_p10_p50_p90": (np.percentile(valid*scale, [10, 50, 90]).round(4).tolist()
                                      if len(valid) else None),
            "scale_mm_per_raw_count": metadata["scale_mm"],
            "host_arrival_gap_ms": metadata["metadata"].get("host_arrival_gap_ms"),
            "method": "segmentation mask intersected with SDK D2C uint16 depth",
            "source": str((folder / f"{tag}_{role}_depth_u16.png").relative_to(root))}


def write_rgbd_research_artifacts(root: Path, trial: int):
    root = Path(root)
    data = read(root / "execution/calibrated_trial.json")
    outcome = read(root / "execution/policy_run.json")
    task = read(root / "result/task_result.json")
    records = data.get("observations", [])
    refs = read(root / "input/calibration_refs.json")
    geometry = PiperGeometry()
    tcp_path = Path(refs.get("tcp", {}).get("path", ""))
    extr_path = Path(refs.get("extrinsics", {}).get("path", ""))
    tcp = read(tcp_path)
    extr = read(extr_path)
    tcp_offset = np.asarray(tcp.get("T_reference_tcp", np.eye(4)))[:3, 3]
    put(root / "input/calibration_used.json", {
        "trial": trial, "files_with_sha256": refs,
        "camera_to_base_direction": extr.get("transform_direction"),
        "top_transform": "T_base_top fixed",
        "wrist_transform": "T_base_link6(q) @ T_link6_wrist at observation state",
        "tcp_transform": "T_base_link6(q) @ T_reference_tcp",
        "depth_grid_intrinsics": "SDK post-D2C depthIntrinsic, per saved RGB-D frame",
        "rgb_intrinsics": "measured K/D for RGB undistortion and projection",
        "depth_unit": "uint16 * scale_mm / 1000 = metres",
        "synchronization": "RGB/depth host gaps logged; robot states read after stop"})
    quality = []
    detections = []
    poses = []
    baskets = []
    transforms = []
    for rec in records:
        tag = rec["tag"]
        for role, field in (("top", "top_cube"), ("wrist", "wrist_cube")):
            det = rec.get(field) or rec.get(role+"_detection")
            quality.append(_depth_quality(root, tag, role, det))
            detections.append({"tag": tag, "role": role,
                               "image": rec.get("refs", {}).get(role),
                               "detection": det})
        if rec.get("top_cube") or rec.get("wrist_cube"):
            pose = {"tag": tag, "coordinate_frame": "base_link",
                    "surface_target_xyz_m": rec.get("target_xyz_m"),
                    "top_surface": rec.get("top_cube"),
                    "wrist_estimate": rec.get("wrist_cube"),
                    "selected_source": rec.get("target_source"),
                    "method_note": "visible surface; object center and orientation are estimates, not known ground truth"}
            top = rec.get("top_cube")
            if top:
                surface = top["xyz_m"]
                pose["candidate_center_xyz_m"] = [surface[0], surface[1], surface[2]/2]
                pose["center_assumption"] = "table z≈0; cube top-face z from segmented depth"
            poses.append(pose)
        if rec.get("basket"):
            baskets.append({"tag": tag, "basket_visible_surface": rec["basket"],
                            "coordinate_frame": "base_link",
                            "opening_status": "requires current RGB-D rim check before placement"})
        state = rec.get("state", {})
        if state.get("joints_rad"):
            T = geometry.link6_transform(state["joints_rad"])
            transforms.append({"tag": tag, "state_timestamp": state.get("timestamp"),
                               "T_base_link6": T.round(7).tolist(),
                               "T_base_wrist": (T @ np.asarray(extr.get("T_link6_wrist", np.eye(4)))).round(7).tolist(),
                               "T_base_tcp": (T @ np.asarray(tcp.get("T_reference_tcp", np.eye(4)))).round(7).tolist()})
    put(root / "perception/cube_detection.json", detections)
    put(root / "perception/cube_3d_pose.json", poses)
    put(root / "perception/basket_3d_pose.json", baskets)
    put(root / "perception/depth_quality.json", quality)
    put(root / "perception/coordinate_transforms.json", transforms)
    first_depth = root / "execution/images/C_scene_top_depth_u16.png"
    if not first_depth.exists():
        first_depth = root / "execution/images/R0_top_depth_u16.png"
    if first_depth.exists():
        depth = cv2.imread(str(first_depth), cv2.IMREAD_UNCHANGED)
        if depth is not None:
            valid = depth > 0
            levels = np.uint8(np.clip(depth / 1200 * 255, 0, 255))
            render = cv2.applyColorMap(255-levels, cv2.COLORMAP_TURBO)
            render[~valid] = 0
            cv2.imwrite(str(root / "perception/aligned_depth_visualization.png"), render)
            target = root / "input/initial_depth_u16.png"
            cv2.imwrite(str(target), depth)
            cv2.imwrite(str(root / "input/initial_depth.png"), depth)
    put(root / "execution/depth/index.json", {"encoding":"uint16 PNG; scale in corresponding rgbd.json",
        "frames":[{"depth":str(p.relative_to(root)),
                   "metadata":str(p.with_name(p.name.replace("_depth_u16.png","_rgbd.json")).relative_to(root))}
                  for p in sorted((root / "execution/images").glob("*_depth_u16.png"))]})
    plan_files = sorted((root / "execution").glob("C_*_plan.json"))
    plans = [read(path) for path in plan_files]
    completed = {item.get("plan") for item in outcome.get("motions", [])
                 if item.get("result", {}).get("ok")}
    candidates = []
    ik = []
    motion_plans = []
    for plan in plans:
        target = plan.get("target_rad")
        candidate = {"stage": plan.get("stage"), "goal_tcp_xyz_mm": plan.get("goal_tcp_xyz_mm"),
                     "coordinate_frame": "base_link", "tcp_reference_frame": "link6",
                     "joint_target_rad": target,
                     "goal_object_center_xyz_mm":plan.get("goal_object_center_xyz_mm"),
                     "held_object_center_link6_m":plan.get("held_object_center_link6_m"),
                     "rim_height_mm":plan.get("rim_height_mm"),
                     "minimum_predicted_tip_z_mm":plan.get("minimum_predicted_tip_z_mm"),
                     "status": "motion_confirmed" if plan.get("stage") in completed else "planned_only"}
        if target:
            T = geometry.link6_transform(target)
            candidate["predicted_tcp_pose"] = (T @ np.asarray(tcp.get("T_reference_tcp", np.eye(4)))).round(6).tolist()
            candidate["predicted_link6_pose"] = T.round(6).tolist()
        candidates.append(candidate)
        ik.append({"stage": plan.get("stage"), "solved": target is not None,
                   "residual_mm": plan.get("ik_error_mm"), "target_rad": target})
        motion_plans.append({"stage": plan.get("stage"), "waypoint_count": len(plan.get("waypoints_rad", [])),
                             "execution_status": candidate["status"], "speed": plan.get("speed"),
                             "reason": plan.get("reason")})
    if outcome.get("error"):
        ik.append({"stage": "runtime_stop", "solved": False,
                   "reason": outcome["error"]})
    put(root / "planning/grasp_candidates.json", candidates)
    put(root / "planning/pregrasp_pose.json", next((v for v in candidates if v["stage"] == "C_high_approach"),
                                                   {"status": "not_planned"}))
    put(root / "planning/ik_results.json", ik)
    put(root / "planning/motion_plan_results.json", motion_plans)
    history = []
    for item in outcome.get("motions", []):
        result = item.get("result", {})
        for state in result.get("samples", []) + [result.get("after")]:
            if not isinstance(state, dict) or not state.get("joints_rad"):
                continue
            T = geometry.link6_transform(state["joints_rad"])
            tcp_pose = T @ np.asarray(tcp.get("T_reference_tcp", np.eye(4)))
            history.append({"stage": item.get("plan"), "segment": item.get("index"),
                            "timestamp": state.get("timestamp"),
                            "tcp_xyz_mm": (tcp_pose[:3, 3]*1000).round(3).tolist(),
                            "T_base_tcp": tcp_pose.round(6).tolist(),
                            "joint_feedback_rad": state["joints_rad"]})
    path = root / "execution/tcp_pose_history.jsonl"
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in history),
                    encoding="utf-8")
    pregrasp = any(p["stage"] in completed for p in candidates
                   if p["stage"] and p["stage"].startswith("C_depth_descent_3"))
    task_path = 0.0
    return_path = 0.0
    for action in outcome.get("motions", []):
        result = action.get("result", {})
        before, after = result.get("before"), result.get("after")
        if not result.get("ok") or not before or not after:
            continue
        distance = math.dist(before["ee_xyz_mm"], after["ee_xyz_mm"])
        if any(word in str(action.get("plan", "")) for word in ("return", "recovery")):
            return_path += distance
        else:
            task_path += distance
    task["task_motion_mm"] = round(task_path, 3)
    task["return_motion_mm"] = round(return_path, 3)
    progress = []
    initial = next((v for v in records if v.get("target_xyz_m") and v.get("tcp_xyz_mm")), None)
    if initial:
        reference = np.asarray(initial["target_xyz_m"]) * 1000
        baseline = float(np.linalg.norm(np.asarray(initial["tcp_xyz_mm"])-reference))
        for rec in records:
            if rec.get("tcp_xyz_mm") and not rec.get("tag", "").startswith("C_recovery"):
                progress.append(baseline-float(np.linalg.norm(np.asarray(rec["tcp_xyz_mm"])-reference)))
        task["net_approach_progress_mm"] = round(max(progress, default=0), 2)
        task["approach_reference"] = "first current-trial RGB-D target in base_link"
    task["pre_grasp_reached"] = bool(task.get("pre_grasp_reached") or pregrasp)
    task["depth_available"] = any(q.get("valid_depth_pixels", 0) > 0 for q in quality)
    task["cube_3d_pose_available"] = bool(poses)
    task["tcp_pose_available"] = bool(history)
    task["ik_success"] = any(v.get("solved") for v in ik)
    task["planner_success"] = bool(plans)
    task["placement_success"] = bool(task.get("place_confirmed", task.get("placement_success", False)))
    task["low_placement"] = data.get("low_placement")
    put(root / "result/task_result.json", task)
    metrics = read(root / "execution/motion_metrics.json")
    metrics["task_ee_path_mm"] = task["task_motion_mm"]
    metrics["return_ee_path_mm"] = task["return_motion_mm"]
    metrics["net_approach_progress_mm"] = task.get("net_approach_progress_mm")
    metrics["pre_grasp_reached"] = task["pre_grasp_reached"]
    put(root / "execution/motion_metrics.json", metrics)
    stop = outcome.get("error") or "none recorded"
    wrist_near = [q for q in quality if q.get("role") == "wrist" and q.get("detected")
                  and q.get("valid_depth_ratio") is not None]
    lowest = min((q["valid_depth_ratio"] for q in wrist_near), default=None)
    (root / "reflection/lessons_learned.md").write_text(
        f"# Trial {trial} observed evidence and next change\n\n"
        f"Observed stop: {stop}.\n\n"
        f"Lowest recorded wrist mask valid-depth ratio: {lowest}. "
        f"Use RGB ray with measured wrist K/D and latest top cube-height estimate when near-depth is invalid. "
        f"Reacquire both objects from fresh RGB-D in each later trial.\n",
        encoding="utf-8")
    required = ["input/calibration_used.json", "input/initial_depth_u16.png",
                "perception/cube_3d_pose.json", "perception/depth_quality.json",
                "planning/grasp_candidates.json", "planning/ik_results.json",
                "execution/tcp_pose_history.jsonl"]
    manifest = read(root / "artifact_manifest.json")
    manifest["rgbd_required"] = required
    manifest["rgbd_missing"] = [name for name in required if not (root / name).exists()]
    put(root / "artifact_manifest.json", manifest)
    return manifest
