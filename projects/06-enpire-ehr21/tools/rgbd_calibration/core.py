"""Plane-based RGB-D calibration with held-out validation, no hardware access.

RGB K/D and depth K/D remain fixed. Estimate depth-to-RGB rigid transform and,
optionally, axial depth scale/bias. Diverse board normals and distances are
required; repeated frames of one pose do not supply independent constraints.
"""

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from enpire.env.forge.piper.projection import align_native_depth
from tools.camera_calibration.core import Board, pixel_rms
from tools.handeye_calibration.core import board_pose


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def check_capture(frame, intrinsics):
    ref = intrinsics["data"]
    meta = frame["metadata"]
    expected = ref.get("capture_profile", {})
    if meta["role"] != ref["role"] or expected.get("rgb_serial") != meta["rgb_serial"]:
        raise ValueError("相机身份与新内参不一致")
    if expected.get("color_input_profile") != meta["color_input_profile"]:
        raise ValueError("彩色流参数与内参标定不一致")
    if list(frame["color"].shape[1::-1]) != ref["image_size"]:
        raise ValueError("彩色图尺寸与内参不同")
    if meta["alignment"] != "disabled_native_sensor_grids":
        raise ValueError("必须采集未对齐的原始深度")


def duplicate(corners, groups):
    for group in groups:
        if (
            min(
                pixel_rms(corners, np.array(group["corners"])),
                pixel_rms(corners[::-1], np.array(group["corners"])),
            )
            < 3
        ):
            return True
    return False


def extract(frame, corners, intrinsics):
    """Select native board-plane points using an inset RGB checkerboard ROI."""
    check_capture(frame, intrinsics)
    p = frame["metadata"]["parameters"]
    transform, rms = board_pose(frame["color"], corners, intrinsics)
    projected = align_native_depth(
        frame["depth"],
        frame["scale_mm"],
        p["depthIntrinsic"],
        p["depthDistortion"],
        p["transform"],
        intrinsics["data"],
    )
    roi = np.zeros(frame["color"].shape[:2], np.uint8)
    cv2.fillConvexPoly(roi, cv2.convexHull(np.rint(corners).astype(np.int32)), 255)
    roi = cv2.erode(roi, np.ones((17, 17), np.uint8))
    source = projected["source_depth_index"]
    indices = np.unique(source[(roi > 0) & (source >= 0)])
    if len(indices) < 150:
        raise ValueError("棋盘内部有效原始深度不足；请靠近一些、避开遮挡或反光")
    i, dd = p["depthIntrinsic"], p["depthDistortion"]
    kd = np.array([[i["fx"], 0, i["cx"]], [0, i["fy"], i["cy"]], [0, 0, 1.0]])
    dist = np.array([dd[k] for k in ("k1", "k2", "p1", "p2", "k3", "k4", "k5", "k6")])
    v, u = np.unravel_index(indices, frame["depth"].shape)
    rays = cv2.undistortPoints(
        np.column_stack((u, v)).astype(float).reshape(-1, 1, 2), kd, dist
    ).reshape(-1, 2)
    rays = np.column_stack((rays, np.ones(len(u))))
    z = frame["depth"][v, u] * frame["scale_mm"] / 1000
    points = rays * z[:, None]
    # Robust plane selection before optimization; never select by fitted residual.
    rng = np.random.default_rng(0)
    best = np.zeros(len(points), bool)
    for _ in range(80):
        a, b, c = points[rng.choice(len(points), 3, replace=False)]
        normal = np.cross(b - a, c - a)
        length = np.linalg.norm(normal)
        if length < 1e-9:
            continue
        keep = np.abs((points - a) @ (normal / length)) < 0.005
        if keep.sum() > best.sum():
            best = keep
    if best.mean() < 0.75 or best.sum() < 150:
        raise ValueError("棋盘深度平面不清楚，请检查表面平整、倾角与遮挡")
    picked = np.flatnonzero(best)
    picked = picked[np.linspace(0, len(picked) - 1, min(300, len(picked))).astype(int)]
    annotated = frame["color"].copy()
    cv2.polylines(
        annotated, [cv2.convexHull(np.rint(corners).astype(np.int32))], True, (255, 0, 255), 1
    )
    cv2.drawChessboardCorners(annotated, Board().pattern, corners.reshape(-1, 1, 2), True)
    visible = (roi > 0) & (source >= 0)
    annotated[visible] = (annotated[visible] * 0.65 + np.array([0, 255, 0]) * 0.35).astype(np.uint8)
    observation = dict(
        rays=rays[picked].tolist(),
        depths_m=z[picked].tolist(),
        normal=transform[:3, 2].tolist(),
        plane_offset_m=float(transform[:3, 2] @ transform[:3, 3]),
        board_center_m=(
            transform[:3, :3] @ Board().object_points().mean(0) + transform[:3, 3]
        ).tolist(),
        pnp_rms_px=rms,
        plane_inlier_fraction=float(best.mean()),
        native_point_count=int(len(indices)),
    )
    return observation, annotated


def diversity(observations):
    normals = np.array([o["normal"] for o in observations])
    singular = np.linalg.svd(normals, compute_uv=False) if len(normals) else np.zeros(3)
    offsets = [o["plane_offset_m"] for o in observations]
    return dict(
        normal_singular_values=singular.tolist(),
        distance_span_mm=float(np.ptp(offsets) * 1000) if offsets else 0,
        sufficient=bool(
            len(singular) == 3 and singular[-1] / singular[0] > 0.035 and np.ptp(offsets) > 0.05
        ),
    )


def unpack(parameters):
    return (
        Rotation.from_rotvec(parameters[:3]).as_matrix(),
        parameters[3:6],
        float(parameters[6]) if len(parameters) > 6 else 1.0,
        float(parameters[7]) if len(parameters) > 6 else 0.0,
    )


def residual(parameters, observations):
    rotation, translation, scale, offset = unpack(parameters)
    values = []
    for o in observations:
        points = np.array(o["rays"]) * (np.array(o["depths_m"]) * scale + offset)[:, None]
        values.append(
            ((points @ rotation.T + translation) @ o["normal"] - o["plane_offset_m"])
            / np.sqrt(len(points))
        )
    return np.concatenate(values)


def measure(parameters, observations):
    rotation, translation, scale, offset = unpack(parameters)
    rows = []
    for o in observations:
        points = np.array(o["rays"]) * (np.array(o["depths_m"]) * scale + offset)[:, None]
        distances = ((points @ rotation.T + translation) @ o["normal"] - o["plane_offset_m"]) * 1000
        rows.append(
            dict(
                rms_mm=float(np.sqrt(np.mean(distances**2))),
                median_mm=float(np.median(distances)),
                p95_abs_mm=float(np.quantile(abs(distances), 0.95)),
            )
        )
    return dict(
        groups=rows,
        rms_mm=float(np.sqrt(np.mean([r["rms_mm"] ** 2 for r in rows]))),
        worst_group_rms_mm=max(r["rms_mm"] for r in rows),
    )


def solve(observations, factory_transform, fit_depth=False):
    if len(observations) < 8:
        raise ValueError("至少需要 8 个不同摆放的求解组，建议 12～20 组")
    coverage = diversity(observations)
    if not coverage["sufficient"]:
        raise ValueError(
            "姿态覆盖不足：请分别左右倾斜、前后倾斜，并改变距离至少约 5 cm；不要只平放平移"
        )
    initial = np.r_[
        Rotation.from_matrix(np.array(factory_transform["rot"]).reshape(3, 3)).as_rotvec(),
        np.array(factory_transform["trans"]) / 1000,
    ]
    if fit_depth:
        initial = np.r_[initial, 1.0, 0.0]
    # Numerical search bounds are recorded, not an acceptance condition.
    low = np.r_[initial[:3] - 0.35, initial[3:6] - 0.15]
    high = np.r_[initial[:3] + 0.35, initial[3:6] + 0.15]
    if fit_depth:
        low, high = np.r_[low, 0.8, -0.1], np.r_[high, 1.2, 0.1]
    fit = least_squares(
        residual,
        initial,
        args=(observations,),
        bounds=(low, high),
        loss="soft_l1",
        f_scale=0.0002,
        x_scale="jac",
        max_nfev=500,
    )
    if not fit.success:
        raise ValueError("数值求解未收敛：" + fit.message)
    # Scale columns before checking identifiability across different units.
    norms = np.linalg.norm(fit.jac, axis=0)
    singular = np.linalg.svd(fit.jac / np.maximum(norms, 1e-12), compute_uv=False)
    if singular[-1] / singular[0] < 1e-4 or np.any(norms < 1e-9):
        raise ValueError("参数不可可靠区分，请增加距离和倾角；若勾选深度比例/零偏，可先取消后求解")
    if np.any(fit.active_mask):
        raise ValueError("求解触及搜索边界，需要检查棋盘尺寸、内参或采集数据")
    rotation, translation, scale, offset = unpack(fit.x)
    return dict(
        parameters=fit.x.tolist(),
        factory_parameters=initial.tolist(),
        depth_to_color=dict(rot=rotation.ravel().tolist(), trans=(translation * 1000).tolist()),
        depth_scale_factor=scale,
        depth_offset_m=offset,
        fit_depth=fit_depth,
        coverage=coverage,
        jacobian_singular_values=singular.tolist(),
        before=measure(initial, observations),
        after=measure(fit.x, observations),
        search_bounds=dict(lower=low.tolist(), upper=high.tolist()),
        method="robust_point_to_plane_fixed_intrinsics",
        applied_to_experiment=False,
    )


def validate(candidate, observations, tolerance_mm=5.0):
    if len(observations) < 3:
        raise ValueError("至少需要 3 个独立验证摆放，建议 5～8 组；验证组不参与求解")
    if not np.isfinite(tolerance_mm) or tolerance_mm <= 0:
        raise ValueError("验证容差须为正数")
    before = measure(candidate["factory_parameters"], observations)
    after = measure(candidate["parameters"], observations)
    return dict(
        before=before,
        after=after,
        tolerance_mm=tolerance_mm,
        plane_validation_passed=after["worst_group_rms_mm"] <= tolerance_mm,
        improved=after["rms_mm"] < before["rms_mm"],
        scope="held_out_board_plane_distance_only",
        physical_edge_alignment_verified=False,
        note="平面距离通过不等于轮廓或机器人定位通过；仍需查看彩色/深度边缘叠加。",
    )


def read_observation(root, group):
    path = Path(root) / group["observation_file"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != group["observation_sha256"]:
        raise ValueError("采集记录已变化，请重新检查该组")
    return json.loads(path.read_text())
