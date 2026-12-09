"""Synthetic geometry tests; no robot or camera is used."""

import json

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from . import core


def test_setback_is_relative_to_tip_and_direction_not_absolute_tcp():
    result = core.geometry([10, 20, 190], [0, 0, -2], 77)
    np.testing.assert_allclose(result["tcp_in_reference_m"], [0.01, 0.02, 0.113])
    with pytest.raises(ValueError, match="零向量"):
        core.geometry([0, 0, 0], [0, 0, 0], 77)


def test_pivot_recovers_tcp_and_fixed_point():
    data = core.demo()
    result = core.pivot([s["T_base_reference"] for s in data["samples"]])
    np.testing.assert_allclose(result["tcp_in_reference_m"], [0.012, -0.006, 0.11], atol=1e-12)
    np.testing.assert_allclose(
        result["fixed_contact_point_in_base_m"], [0.3, 0.05, 0.35], atol=1e-12
    )
    assert result["fit_residuals"]["rms_mm"] < 1e-8


def test_pivot_reports_contact_inconsistency():
    data = core.demo()
    poses = [np.array(s["T_base_reference"]) for s in data["samples"]]
    poses[3][0, 3] += 0.006
    result = core.pivot(poses)
    assert result["fit_residuals"]["max_mm"] > 3


@pytest.mark.parametrize("rotating", [False, True])
def test_degenerate_pivot_rejected(rotating):
    poses = [np.eye(4) for _ in range(8)]
    for i, pose in enumerate(poses):
        if rotating:
            pose[:3, :3] = Rotation.from_euler("z", i * 0.2).as_matrix()
        pose[:3, 3] = [i * 0.01, 0.2, 0.3]
    with pytest.raises(ValueError, match="退化"):
        core.pivot(poses)


def test_rotation_and_units():
    pose = core.pose_from_rpy([100, 200, 300], [90, 0, 90])
    np.testing.assert_allclose(pose[:3, 3], [0.1, 0.2, 0.3])
    np.testing.assert_allclose(pose[:3, :3] @ [0, 1, 0], [0, 0, 1], atol=1e-12)
    wrong = np.eye(4)
    wrong[0, 0] = -1
    with pytest.raises(ValueError, match="正交"):
        core.transform(wrong)


def test_pose_roundtrip_and_wrong_unit_rejection(tmp_path):
    data = core.demo()
    definition = core.settings("demo_reference", 77, 40)
    path = tmp_path / "poses.json"
    core.save_poses(path, definition, data["samples"], "simulation")
    restored = core.load_poses(path)
    assert restored["definition"]["setback_from_tip_mm"] == 77
    assert restored["source"] == "simulation"
    restored["translation_unit"] = "mm"
    path.write_text(json.dumps(restored))
    with pytest.raises(ValueError, match="translation_unit"):
        core.load_poses(path)


def test_export_transform_direction_and_scope(tmp_path):
    result = core.geometry([10, 20, 190], [0, 0, -1], 77)
    definition = core.settings("link6", 77, 40)
    path = core.export(tmp_path, definition, result, {})
    data = json.loads(path.read_text())
    np.testing.assert_allclose(
        np.array(data["T_reference_tcp"]) @ [0, 0, 0, 1], [0.01, 0.02, 0.113, 1]
    )
    assert data["applied_to_robot"] is False
    assert data["orientation_calibrated"] is False
    assert data["controller_reference_equivalence_verified"] is False


def test_ui_invalidates_result_and_keeps_simulation_label(tmp_path):
    import tkinter as tk

    from .app import App

    try:
        root = tk.Tk()
    except tk.TclError as error:
        pytest.skip(str(error))
    root.withdraw()
    ui = App(root, tmp_path)
    try:
        assert ui.setback.get() == "77"
        assert ui.reference.get() == ""
        ui.demo()
        assert ui.result["source"] == "simulation"
        assert "模拟" in ui.result_text.get()
        ui.setback.set("76")
        assert ui.result is None
        with pytest.raises(ValueError, match="共同设置"):
            ui.check_sample_settings()
    finally:
        root.destroy()
