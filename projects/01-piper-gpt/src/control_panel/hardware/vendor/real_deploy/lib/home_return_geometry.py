"""Environment-owned Home planning with checked near-zero joint goals."""

from __future__ import annotations

import math

import numpy as np
from scipy.spatial.transform import Rotation


def checked_home_path(geometry, start, home, tip_offset_m, tip_floor_mm):
    """Avoid fractional goals near zero without changing arrival tolerances.

    The 0.5 degree planning band covers trial 15's -0.288 degree joint-4
    target. Every changed pose and the interpolated path are checked again.
    If normalization is rejected, the unchanged path must independently pass
    all checks. This function does not authorize controller motion.
    """
    if len(start) != 6 or len(home) != 6:
        raise ValueError("Home planning requires six joint values")
    if not all(math.isfinite(v) for v in [*start, *home, tip_floor_mm]):
        raise ValueError("Home planning received nonfinite values")
    if max(abs(v) for v in home) > 0.02:
        raise ValueError("Recorded Home is not near zero")
    raw = geometry.plan_linear_joints(start, home, max_step_rad=0.035, min_ee_z_mm=200)
    try:
        path, report = _check_home_candidate(
            geometry, start, raw, tip_offset_m, tip_floor_mm, normalize=True
        )
        report.update(normalization_applied=True, normalization_rejection_reason=None)
        return path, report
    except ValueError as rejection:
        # No motion has been sent. Preserve the original route, then apply
        # the same dense checks to every segment before returning any plan.
        path, report = _check_home_candidate(
            geometry, start, raw, tip_offset_m, tip_floor_mm, normalize=False
        )
        report.update(normalization_applied=False,
                      normalization_rejection_reason=str(rejection))
        return path, report


def _check_home_candidate(geometry, start, raw, tip_offset_m, tip_floor_mm, *, normalize):
    band = math.radians(0.5)
    path = []
    previous = list(start)
    heights = []
    shifts = []
    angles = []
    changes = 0
    for original in raw:
        q = [0.0 if normalize and abs(v) < band else v for v in original]
        changes += sum(a != b for a, b in zip(q, original))
        if max(abs(a - b) for a, b in zip(previous, q)) < 1e-10:
            continue
        if max(abs(a - b) for a, b in zip(previous, q)) > 0.045:
            raise ValueError("Normalized Home path exceeds joint step limit")
        original_T = geometry.link6_transform(original)
        adjusted_T = geometry.link6_transform(q)
        shift = float(
            np.linalg.norm(
                np.asarray(geometry.tcp_xyz_mm(q, tip_offset_m))
                - geometry.tcp_xyz_mm(original, tip_offset_m)
            )
        )
        angle = float(
            np.linalg.norm(
                Rotation.from_matrix(original_T[:3, :3].T @ adjusted_T[:3, :3]).as_rotvec()
            )
            * 180
            / math.pi
        )
        if shift > 3 or angle > 2:
            raise ValueError("Normalized Home pose exceeds 3mm/2deg deviation")
        shifts.append(shift)
        angles.append(angle)
        # Dense geometry checks do not become transmitted fractional targets.
        checks = geometry.plan_linear_joints(previous, q, max_step_rad=0.005, min_ee_z_mm=200)
        for sample in [previous, *checks]:
            if geometry.ee_xyz_mm(sample)[2] < 200:
                raise ValueError("Home path starts below the high return corridor")
            T = geometry.link6_transform(sample)
            low = geometry.tcp_xyz_mm(sample, tip_offset_m)[2] - 35 * abs(T[2, 1])
            if low < tip_floor_mm:
                raise ValueError("Normalized Home path violates finger clearance")
            heights.append(float(low))
        path.append(q)
        previous = q
    if not path:
        # No joint move is needed; the caller must still confirm live idle.
        return [], {
            "zero_band_deg": 0.5,
            "modified_joint_values": changes,
            "no_motion_needed": True,
        }
    return path, {
        "zero_band_deg": 0.5,
        "modified_joint_values": changes,
        "maximum_tip_deviation_mm": max(shifts),
        "maximum_rotation_deviation_deg": max(angles),
        "minimum_open_finger_z_mm": min(heights),
        "maximum_joint_step_rad": max(
            max(abs(a - b) for a, b in zip(x, y)) for x, y in zip([start, *path[:-1]], path)
        ),
        "geometry_only": True,
        "arrival_tolerance_changed": False,
    }
