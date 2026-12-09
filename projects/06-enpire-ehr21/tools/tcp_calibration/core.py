"""TCP geometry and fixed-point least squares, with explicit frame conventions."""

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np
from scipy.spatial.transform import Rotation


def vector(value):
    result = np.asarray(value, dtype=float)
    if result.shape != (3,) or not np.isfinite(result).all():
        raise ValueError("需要三个有限数值")
    return result.copy()


def transform(value):
    result = np.asarray(value, dtype=float)
    if result.shape != (4, 4) or not np.isfinite(result).all():
        raise ValueError("位姿必须为有限的 4×4 齐次矩阵")
    r = result[:3, :3]
    if not np.allclose(result[3], [0, 0, 0, 1], atol=1e-8):
        raise ValueError("齐次矩阵最后一行必须为 [0,0,0,1]")
    if not np.allclose(r.T @ r, np.eye(3), atol=1e-5) or not np.isclose(
        np.linalg.det(r), 1, atol=1e-5
    ):
        raise ValueError("旋转矩阵必须正交且行列式为 +1")
    return result


def pose_from_rpy(xyz_mm, rpy_deg):
    result = np.eye(4)
    result[:3, 3] = vector(xyz_mm) / 1000
    # Extrinsic xyz: column-vector rotation Rz(yaw) @ Ry(pitch) @ Rx(roll).
    result[:3, :3] = Rotation.from_euler("xyz", vector(rpy_deg), degrees=True).as_matrix()
    return result


def settings(reference, setback_mm, opening_mm, note=""):
    reference = reference.strip()
    if not reference:
        raise ValueError("请填写已确认的末端参考坐标系名称")
    setback_mm, opening_mm = float(setback_mm), float(opening_mm)
    if not np.isfinite([setback_mm, opening_mm]).all() or setback_mm <= 0 or opening_mm < 0:
        raise ValueError("退入距离必须 > 0，夹爪开口必须 ≥ 0，且均为有限数值")
    return {
        "reference_frame": reference,
        "base_frame": "base_link",
        "tcp_definition": "B: midplane between fingers, recessed from fingertip toward root",
        "setback_from_tip_mm": setback_mm,
        "gripper_opening_mm": opening_mm,
        "operator_note": note.strip(),
        "tcp_axis_definition": "parallel_to_reference_axes_by_definition_not_orientation_calibration",
    }


def geometry(tip_center_mm, rootward_direction, setback_mm):
    tip = vector(tip_center_mm)
    direction = vector(rootward_direction)
    length = np.linalg.norm(direction)
    if length < 1e-9:
        raise ValueError("指尖到根部方向不能为零向量")
    if not np.isfinite(setback_mm) or setback_mm <= 0:
        raise ValueError("退入距离必须为有限正数")
    direction /= length
    tcp = (tip + float(setback_mm) * direction) / 1000
    return {
        "method": "measured_geometry",
        "source": "operator_measurements",
        "tcp_in_reference_m": tcp.tolist(),
        "tip_center_in_reference_mm": tip.tolist(),
        "rootward_unit_vector_in_reference": direction.tolist(),
        "setback_applied_mm": float(setback_mm),
        "position_estimated": True,
        "fit_residuals": None,
    }


def pivot(poses):
    if len(poses) < 6:
        raise ValueError("固定点法至少需要 6 组不同姿态，建议 12～20 组")
    matrices = [transform(p) for p in poses]
    a = np.vstack([np.hstack((t[:3, :3], -np.eye(3))) for t in matrices])
    b = np.concatenate([-t[:3, 3] for t in matrices])
    solution, _, rank, singular = np.linalg.lstsq(a, b, rcond=None)
    condition = float(singular[0] / singular[-1]) if singular[-1] > 0 else float("inf")
    if rank != 6 or not np.isfinite(condition) or condition > 1000:
        raise ValueError("姿态退化：需要绕不同方向改变姿态，不能只平移或只绕单一轴旋转")
    errors = (a @ solution - b).reshape(-1, 3)
    distances = np.linalg.norm(errors, axis=1) * 1000
    return {
        "method": "fixed_point_pivot",
        "tcp_in_reference_m": solution[:3].tolist(),
        "fixed_contact_point_in_base_m": solution[3:].tolist(),
        "position_estimated": True,
        "sample_count": len(poses),
        "matrix_condition": condition,
        "fit_residuals": {
            "rms_mm": float(np.sqrt(np.mean(distances**2))),
            "max_mm": float(distances.max()),
            "per_sample_mm": distances.tolist(),
        },
        "notes": "拟合残差不是独立精度验证；固定接触点不是世界坐标系原点。",
    }


def load_poses(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or data.get("translation_unit") != "m":
        raise ValueError("位姿文件需要 schema_version=1，translation_unit=m")
    if data.get("transform_direction") != "T_base_reference":
        raise ValueError("必须明确指定 T_base_reference：参考坐标系中的点变换到基座系")
    if data.get("source") not in ("real", "simulation"):
        raise ValueError("source 必须为 real 或 simulation")
    if not data.get("reference_frame") or data.get("base_frame") != "base_link":
        raise ValueError("需指定 reference_frame 及 base_frame=base_link")
    samples = data.get("samples", [])
    if not samples:
        raise ValueError("没有位姿样本")
    for sample in samples:
        transform(sample["T_base_reference"])
    return data


def save_poses(path, definition, samples, source):
    for sample in samples:
        transform(sample["T_base_reference"])
    data = {
        "schema_version": 1,
        "translation_unit": "m",
        "transform_direction": "T_base_reference",
        "source": source,
        "base_frame": definition["base_frame"],
        "reference_frame": definition["reference_frame"],
        "definition": definition,
        "samples": samples,
    }
    Path(path).write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )


def export(root, definition, result, inputs):
    if not result:
        raise ValueError("请先求解 TCP")
    matrix = np.eye(4)
    matrix[:3, 3] = vector(result["tcp_in_reference_m"])
    now = datetime.now(timezone.utc)
    data = {
        "schema_version": 1,
        "type": "tcp_position_calibration",
        "created_at": now.isoformat(),
        "definition": definition,
        "result": result,
        "inputs": inputs,
        "T_reference_tcp": matrix.tolist(),
        "translation_unit": "m",
        "transform_direction": "p_reference = T_reference_tcp @ p_tcp",
        "T_world_base": np.eye(4).tolist(),
        "world_frame_definition": "world coincides with kinematic base_link",
        "orientation_calibrated": False,
        "independent_accuracy_verified": False,
        "applied_to_robot": False,
        "controller_reference_equivalence_verified": False,
    }
    # Serialize before creating an output directory to reject non-finite inputs.
    encoded = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    directory = Path(root).expanduser() / (now.strftime("%Y%m%dT%H%M%SZ_") + uuid4().hex[:8])
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "tcp.json").write_text(encoded, encoding="utf-8")
    return directory / "tcp.json"


def demo():
    point = np.array([0.012, -0.006, 0.11])
    contact = np.array([0.3, 0.05, 0.35])
    rotations = Rotation.from_euler(
        "xyz", [[i * 7, (i % 4 - 2) * 15, (i % 3 - 1) * 25] for i in range(12)], degrees=True
    )
    samples = []
    for r in rotations.as_matrix():
        t = np.eye(4)
        t[:3, :3], t[:3, 3] = r, contact - r @ point
        samples.append({"T_base_reference": t.tolist()})
    return {
        "schema_version": 1,
        "source": "simulation",
        "translation_unit": "m",
        "transform_direction": "T_base_reference",
        "base_frame": "base_link",
        "reference_frame": "demo_reference",
        "samples": samples,
    }
