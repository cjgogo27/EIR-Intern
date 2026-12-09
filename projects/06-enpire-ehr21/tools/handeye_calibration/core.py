"""Metre, column-vector transforms; T_A_B maps points in B into A."""
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial.transform import Rotation

from tools.camera_calibration.core import Board, pixel_rms
from tools.tcp_calibration.core import transform

MAX_RESIDUAL_MM = 10
MAX_RESIDUAL_DEG = 5


class ResidualError(ValueError):
    """Rejected fit retaining residuals in the input sample order."""

    def __init__(self, message, fit):
        super().__init__(message)
        self.fit = fit


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_intrinsics(path, role):
    data = json.loads(Path(path).read_text())
    if data.get("role") != role or data.get("distortion_model") != "opencv_pinhole_k1_k2_p1_p2_k3":
        raise ValueError("内参角色或畸变模型不匹配")
    k, d = np.asarray(data["K"], float), np.asarray(data["D"], float)
    if k.shape != (3, 3) or d.size != 5 or not np.isfinite(k).all() or not np.isfinite(d).all():
        raise ValueError("内参格式无效")
    if k[0, 0] <= 0 or k[1, 1] <= 0 or not np.allclose(k[2], [0, 0, 1]):
        raise ValueError("内参矩阵无效")
    if data.get("board") != {"columns": 9, "rows": 6, "square_mm": 19.5}:
        raise ValueError("本工作台使用 9×6 内角点、19.5 mm 棋盘")
    return {"path": str(Path(path).resolve()), "sha256": digest(path), "data": data}


def board_pose(image, corners, intrinsics):
    data = intrinsics["data"]
    if list(image.shape[1::-1]) != data["image_size"]:
        raise ValueError("图像分辨率与内参不同；不可缩放或裁剪")
    points = np.asarray(corners, np.float32).reshape(-1, 2)
    if points.shape != (54, 2) or not np.isfinite(points).all():
        raise ValueError("需要全部 54 个内角点")
    obj = Board().object_points()
    k, d = np.asarray(data["K"]), np.asarray(data["D"])
    ok, rv, tv = cv2.solvePnP(obj, points, k, d, flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        raise ValueError("棋盘位姿求解失败")
    t = np.eye(4)
    t[:3, :3], t[:3, 3] = cv2.Rodrigues(rv)[0], tv.ravel()
    if np.min((obj @ t[:3, :3].T + t[:3, 3])[:, 2]) <= 0:
        raise ValueError("棋盘位姿位于相机后方")
    projected = cv2.projectPoints(obj, rv, tv, k, d)[0]
    rms = pixel_rms(points, projected)
    if rms > 1.5:
        raise ValueError(f"角点重投影误差 {rms:.2f} px 过大，请重新采集")
    return transform(t), rms


def mean_transform(matrices):
    matrices = np.array([transform(t) for t in matrices])
    result = np.eye(4)
    result[:3, :3] = Rotation.from_matrix(matrices[:, :3, :3]).mean().as_matrix()
    result[:3, 3] = matrices[:, :3, 3].mean(axis=0)
    return result


def consistency(matrices, center):
    translations = [np.linalg.norm(t[:3, 3] - center[:3, 3]) * 1000 for t in matrices]
    rotations = [np.rad2deg(Rotation.from_matrix(center[:3, :3].T @ t[:3, :3]).magnitude())
                 for t in matrices]
    return {"rms_mm": float(np.sqrt(np.mean(np.square(translations)))),
            "max_mm": float(max(translations)), "max_deg": float(max(rotations)),
            "per_sample_mm": translations, "per_sample_deg": rotations}


def solve_wrist(samples):
    if len(samples) < 12:
        raise ValueError("至少 12 组，建议 20～30 组不同姿态")
    g = [transform(s["T_base_link6"]) for s in samples]
    c = [transform(s["T_camera_board"]) for s in samples]
    relative = [g[0][:3, :3].T @ x[:3, :3] for x in g[1:]]
    vectors = Rotation.from_matrix(relative).as_rotvec()
    singular = np.linalg.svd(vectors, compute_uv=False)
    if singular[1] < 0.15 or singular[1] / max(singular[0], 1e-9) < 0.1:
        raise ValueError("旋转覆盖不足：需要绕至少两个不同方向改变姿态")
    r, t = cv2.calibrateHandEye([x[:3, :3] for x in g], [x[:3, 3] for x in g],
                              [x[:3, :3] for x in c], [x[:3, 3] for x in c],
                              method=cv2.CALIB_HAND_EYE_PARK)
    x = np.eye(4)
    x[:3, :3], x[:3, 3] = r, t.ravel()
    transform(x)
    board_estimates = [a @ x @ b for a, b in zip(g, c)]
    center = mean_transform(board_estimates)
    fit = consistency(board_estimates, center)
    if fit["max_mm"] > MAX_RESIDUAL_MM or fit["max_deg"] > MAX_RESIDUAL_DEG:
        raise ResidualError(f"棋盘固定性残差过大：{fit['max_mm']:.1f} mm / {fit['max_deg']:.1f}°。"
                         "检查角点原点、棋盘移动、位姿配对和模型", fit)
    return {"T_link6_wrist": x.tolist(), "T_base_board": center.tolist(),
            "fit": fit, "sample_count": len(samples), "method": "opencv_PARK",
            "rotation_singular_values": singular.tolist()}


def solve_top(samples, wrist):
    if len(samples) < 3:
        raise ValueError("至少保存 3 张 top 静止棋盘图像，建议 5 张")
    b = transform(wrist["T_base_board"])
    values = [b @ np.linalg.inv(transform(s["T_camera_board"])) for s in samples]
    center = mean_transform(values)
    fit = consistency(values, center)
    if fit["max_mm"] > MAX_RESIDUAL_MM or fit["max_deg"] > MAX_RESIDUAL_DEG:
        raise ResidualError("top 重复观测不一致，请检查棋盘原点和棋盘是否移动", fit)
    return {"T_base_top": center.tolist(), "fit": fit, "sample_count": len(samples),
            "method": "fixed_board_transfer_from_wrist",
            "note": "重复帧仅反映重复性；继承 wrist、运动学模型和棋盘的系统误差"}


def validate_reused_wrist(source, wrist_intrinsics, urdf_sha256):
    """Validate a saved fixed wrist transform without reusing its old board/top."""
    expected = {"translation_unit": "m", "base_frame": "base_link",
                "reference_frame": "link6", "camera_frame": "RGB optical",
                "transform_direction": "p_A = T_A_B @ p_B"}
    if any(source.get(k) != v for k, v in expected.items()):
        raise ValueError("旧 wrist 外参的单位、坐标系或变换方向不匹配")
    transform(source["T_link6_wrist"])
    if source.get("urdf_sha256") != urdf_sha256:
        raise ValueError("旧 wrist 外参与当前机器人模型不匹配")
    if source.get("wrist_intrinsics_sha256") != wrist_intrinsics["sha256"]:
        raise ValueError("旧 wrist 外参与当前 wrist 内参不匹配，请加载原内参")
    if not source.get("sha256") or not source.get("path"):
        raise ValueError("旧 wrist 外参缺少来源信息")
    return source


def load_reused_wrist(path, wrist_intrinsics, urdf_sha256):
    """Import only X from an exported calibration, with verified provenance."""
    path = Path(path).resolve()
    data = json.loads(path.read_text())
    session = path.parent / data.get("session", "session.json")
    if not session.is_file() or digest(session) != data.get("session_sha256"):
        raise ValueError("旧外参对应的 session.json 缺失或哈希不一致")
    original = json.loads(session.read_text())
    if not np.array_equal(transform(data["T_link6_wrist"]),
                          transform(original["results"]["wrist"]["T_link6_wrist"])):
        raise ValueError("旧外参与来源会话的 wrist 变换不一致")
    source = {k: data.get(k) for k in ("translation_unit", "base_frame", "reference_frame",
                                     "camera_frame", "transform_direction", "T_link6_wrist")}
    source.update(path=str(path), sha256=digest(path), source_session_sha256=digest(session),
                  urdf_sha256=original.get("urdf_sha256"),
                  wrist_intrinsics_sha256=original.get("intrinsics", {}).get("wrist", {}).get("sha256"))
    return validate_reused_wrist(source, wrist_intrinsics, urdf_sha256)


def locate_board_with_known_wrist(samples, source):
    """Estimate a NEW fixed board pose, holding calibrated X exactly fixed."""
    if len(samples) < 3:
        raise ValueError("重新定位棋盘至少需要 3 组 wrist 停稳观测，建议 5 组不同视角")
    x = transform(source["T_link6_wrist"])
    estimates = [transform(s["T_base_link6"]) @ x @ transform(s["T_camera_board"])
                 for s in samples]
    center = mean_transform(estimates)
    fit = consistency(estimates, center)
    if fit["max_mm"] > MAX_RESIDUAL_MM or fit["max_deg"] > MAX_RESIDUAL_DEG:
        raise ResidualError("新棋盘定位残差过大，请检查原点、棋盘移动、wrist 安装和位姿配对", fit)
    return {"T_link6_wrist": x.tolist(), "T_base_board": center.tolist(),
            "fit": fit, "sample_count": len(samples), "method": "fixed_known_wrist_board_localization",
            "wrist_reestimated": False, "wrist_source": source,
            "note": "仅重新定位棋盘；旧 wrist 外参保持不变。一致性不能证明绝对定位精度。"}
