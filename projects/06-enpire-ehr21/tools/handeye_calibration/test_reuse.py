"""Reuse an unchanged wrist calibration to locate a newly placed board."""
import json
import tkinter as tk

import numpy as np
import pytest

from .core import (digest, load_intrinsics, load_reused_wrist,
                   locate_board_with_known_wrist, solve_top)
from .test_handeye import intrinsics, matrix, scenario


def export_source(tmp_path, urdf_hash, wrist_intr):
    x, old_board, _ = scenario()
    session = tmp_path / "session.json"
    session.write_text(json.dumps({"urdf_sha256": urdf_hash,
        "intrinsics": {"wrist": wrist_intr},
        "results": {"wrist": {"T_link6_wrist": x.tolist(), "T_base_board": old_board.tolist()}}}))
    path = tmp_path / "extrinsics.json"
    path.write_text(json.dumps({"translation_unit": "m", "base_frame": "base_link",
        "reference_frame": "link6", "camera_frame": "RGB optical",
        "transform_direction": "p_A = T_A_B @ p_B", "T_link6_wrist": x.tolist(),
        "T_base_board": old_board.tolist(), "T_base_top": np.eye(4).tolist(),
        "session": "session.json", "session_sha256": digest(session)}))
    return path


def new_samples():
    x, _, samples = scenario()
    board = matrix([.2, -.1, .4], [.5, -.15, .07])
    for s in samples[:5]:
        s["T_camera_board"] = (np.linalg.inv(x) @ np.linalg.inv(s["T_base_link6"]) @ board).tolist()
    return x, board, samples[:5]


def test_relocate_board_keeps_wrist_exact_and_updates_top(tmp_path, monkeypatch):
    intr = load_intrinsics(intrinsics(tmp_path, "wrist"), "wrist")
    path = export_source(tmp_path, "model", intr)
    source = load_reused_wrist(path, intr, "model")
    assert "T_base_board" not in source and "T_base_top" not in source
    x, board, samples = new_samples()
    def forbidden(*args, **kwargs):
        raise AssertionError("Must not re-estimate wrist hand-eye")
    monkeypatch.setattr("cv2.calibrateHandEye", forbidden)
    solved = locate_board_with_known_wrist(samples, source)
    assert solved["T_link6_wrist"] == source["T_link6_wrist"]
    np.testing.assert_allclose(solved["T_base_board"], board, atol=1e-12)
    top = matrix([2.8, -.2, .1], [.1, -.3, .9])
    obs = [{"T_camera_board": (np.linalg.inv(top) @ board).tolist()} for _ in range(3)]
    np.testing.assert_allclose(solve_top(obs, solved)["T_base_top"], top, atol=1e-12)


def test_new_board_motion_and_insufficient_samples_rejected():
    x, _, samples = new_samples()
    with pytest.raises(ValueError, match="至少"):
        locate_board_with_known_wrist(samples[:2], {"T_link6_wrist": x.tolist()})
    samples[-1]["T_camera_board"][0][3] += .15
    with pytest.raises(ValueError, match="残差"):
        locate_board_with_known_wrist(samples, {"T_link6_wrist": x.tolist()})


@pytest.mark.parametrize("field,value", [("translation_unit", "mm"), ("base_frame", "world"),
    ("reference_frame", "tcp"), ("camera_frame", "depth"), ("transform_direction", "inverse")])
def test_wrong_conventions_rejected(tmp_path, field, value):
    intr = load_intrinsics(intrinsics(tmp_path, "wrist"), "wrist")
    path = export_source(tmp_path, "model", intr)
    d = json.loads(path.read_text()); d[field] = value; path.write_text(json.dumps(d))
    with pytest.raises(ValueError):
        load_reused_wrist(path, intr, "model")


def test_source_hash_intrinsics_and_model_mismatch_rejected(tmp_path):
    intr = load_intrinsics(intrinsics(tmp_path, "wrist"), "wrist")
    path = export_source(tmp_path, "model", intr)
    with pytest.raises(ValueError, match="模型"):
        load_reused_wrist(path, intr, "changed")
    with pytest.raises(ValueError, match="内参"):
        load_reused_wrist(path, {**intr, "sha256": "changed"}, "model")
    session = tmp_path / "session.json"; session.write_text(session.read_text() + " ")
    with pytest.raises(ValueError, match="哈希"):
        load_reused_wrist(path, intr, "model")


def test_ui_reuse_export_restore_and_invalidate(tmp_path, monkeypatch, calibration_station):
    from .app import App
    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected hardware access")
    monkeypatch.setattr("cv2.VideoCapture", forbidden)
    monkeypatch.setattr("tools.handeye_calibration.app.Receiver", forbidden)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("No display")
    root.withdraw()
    app = App(root, tmp_path / "new", intrinsics(tmp_path, "wrist"), intrinsics(tmp_path, "top"), station=calibration_station)
    try:
        path = export_source(tmp_path, digest(app.urdf), app.intrinsics["wrist"])
        original = path.read_bytes()
        app.import_wrist(path)
        assert not app.results and not app.samples and app.directory is None
        assert "定位新棋盘" in app.wrist_solve_button["text"]
        app.ready.set(True)
        with pytest.raises(ValueError, match="安装"):
            app.solve("wrist")
        app.wrist_mount_unchanged.set(True)
        with pytest.raises(ValueError, match="先"):
            app.solve("top")
        x, board, samples = new_samples()
        app.samples = [{**s, "role": "wrist", "enabled": True, "id": str(i), "pnp_rms_px": .1}
                       for i, s in enumerate(samples)]
        app.directory = tmp_path / "new"; app.directory.mkdir()
        app.solve("wrist")
        assert app.results["wrist"]["T_link6_wrist"] == x.tolist()
        top = matrix([2.8, -.2, .1], [.1, -.3, .9])
        app.samples += [{"T_camera_board": (np.linalg.inv(top) @ board).tolist(),
            "role": "top", "enabled": True, "id": "t"+str(i), "pnp_rms_px": .1} for i in range(3)]
        app.solve("top")
        exported = json.loads((app.directory / "extrinsics.json").read_text())
        assert exported["T_link6_wrist"] == x.tolist()
        assert exported["workflow"] == "fixed_board_reused_wrist_top"
        assert exported["independent_accuracy_verified"] is False
        assert path.read_bytes() == original
        source2 = load_reused_wrist(app.directory / "extrinsics.json", app.intrinsics["wrist"], digest(app.urdf))
        assert source2["T_link6_wrist"] == x.tolist()
        session = app.directory / "session.json"
        app.samples = []; app.restore(session)
        assert app.reused_wrist and not app.wrist_mount_unchanged.get() and not app.ready.get()
        app.tree.selection_set("0"); app.toggle()
        assert not app.results and app.reused_wrist
        assert not (app.directory / "extrinsics.json").exists()
        assert list(app.directory.glob("extrinsics_superseded_*.json"))
        assert app.receiver is None and app.camera_thread is None
    finally:
        app.close()
