"""Conservative box envelope inside an open gripper; no robot commands."""
from __future__ import annotations

import numpy as np


def open_gap_report(transform, tip_offset_m, opening_m, box, center_m,
                    table_z_m, *, uncertainty_mm, margin_mm=3.0, maximum_opening_m=.07):
    """Check the box slab reached by the fingers in link6 local Y.

    This is a necessary clearance check, not a complete collision certificate.
    Suggested XY changes are diagnostic only and must be reobserved and planned.
    """
    T = np.asarray(transform, float)
    offset = np.asarray(tip_offset_m, float)
    center = np.asarray(center_m, float)
    short = np.r_[box["short_axis_xy"], 0.0].astype(float)
    scalars = [maximum_opening_m, opening_m, table_z_m, uncertainty_mm, margin_mm,
               box["short_width_m"], box["long_width_m"]]
    if (T.shape != (4, 4) or offset.shape != (3,) or center.shape != (3,)
            or short.shape != (3,) or not np.isfinite(T).all()
            or not np.isfinite(offset).all() or not np.isfinite(center).all()
            or not np.isfinite(short).all() or not np.isfinite(scalars).all()
            or not 0 < opening_m <= maximum_opening_m <= .1 or uncertainty_mm < 0 or margin_mm < 3
            or not 0 < box["short_width_m"] <= box["long_width_m"]
            or table_z_m >= center[2] or np.linalg.norm(short) < .9
            or not np.allclose(T[:3, :3].T @ T[:3, :3], np.eye(3), atol=1e-5)
            or not np.isclose(np.linalg.det(T[:3, :3]), 1, atol=1e-5)
            or not np.allclose(T[3], [0, 0, 0, 1])):
        raise ValueError("Invalid box/open-gripper clearance inputs")
    short /= np.linalg.norm(short)
    long = np.cross(short, [0., 0., 1.])
    axis = T[:3, 1]
    tip = T[:3, :3] @ offset + T[:3, 3]
    lowest = tip[2] - opening_m * abs(axis[2]) / 2
    report = {"lowest_finger_z_mm": float(lowest * 1000),
              "uncertainty_mm": float(uncertainty_mm),
              "required_margin_mm": float(margin_mm),
              "opening_mm": float(opening_m * 1000),
              "engaged": bool(lowest <= center[2] + margin_mm / 1000),
              "complete_collision_certificate": False}
    if not report["engaged"]:
        return {**report, "accepted": True}
    bottom = min(center[2], max(table_z_m, lowest))
    points = np.array([
        center + s * short * box["short_width_m"] / 2
        + long_sign * long * box["long_width_m"] / 2
        + [0, 0, z - center[2]]
        for s in (-1, 1) for long_sign in (-1, 1) for z in (bottom, center[2])
    ])
    positions = (points - tip) @ axis
    lo, hi = float(positions.min()), float(positions.max())
    margins = np.array([opening_m / 2 + lo, opening_m / 2 - hi]) * 1000
    horizontal = axis[:2] @ axis[:2]
    correction = ((lo + hi) / 2 * axis[:2] / horizontal * 1000
                  if horizontal > .1 else None)
    return {**report, "local_y_bounds_mm": [lo * 1000, hi * 1000],
            "side_clearances_mm": margins.tolist(),
            "minimum_clearance_after_uncertainty_mm": float(margins.min() - uncertainty_mm),
            "accepted": bool(margins.min() - uncertainty_mm >= margin_mm),
            "diagnostic_centering_xy_mm": None if correction is None else correction.tolist(),
            "correction_is_not_a_motion_command": True}
