import copy
import json
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from tools.camera_calibration.core import atomic_json
from tools.rgbd_calibration import core
from tools.rgbd_calibration.app import Workbench


def synthetic(count=16, scale=1.025, offset=-0.006, seed=12):
    rng = np.random.default_rng(seed)
    rotation = Rotation.from_rotvec([0.012, -0.018, 0.007]).as_matrix()
    translation = np.array([-0.031, 0.002, -0.001])
    observations = []
    for _ in range(count):
        normal = Rotation.from_euler("xy", rng.uniform(-35, 35, 2), degrees=True).apply(
            [0.0, 0.0, 1.0]
        )
        distance = rng.uniform(0.4, 0.95)
        rays = np.column_stack((rng.uniform(-0.25, 0.25, (250, 2)), np.ones(250)))
        true_z = (distance - normal @ translation) / (rays @ rotation.T @ normal)
        observations.append(
            dict(
                rays=rays.tolist(),
                depths_m=((true_z - offset) / scale).tolist(),
                normal=normal.tolist(),
                plane_offset_m=distance,
            )
        )
    factory = dict(rot=np.eye(3).ravel().tolist(), trans=[-30.0, 0.0, 0.0])
    return observations, factory, rotation, translation


def test_recovers_known_transform_and_depth_parameters_on_held_out_data():
    train, factory, rotation, translation = synthetic()
    candidate = core.solve(train, factory, fit_depth=True)
    json.dumps(candidate, allow_nan=False)
    estimated = np.array(candidate["depth_to_color"]["rot"]).reshape(3, 3)
    np.testing.assert_allclose(estimated, rotation, atol=1e-5)
    np.testing.assert_allclose(
        np.array(candidate["depth_to_color"]["trans"]) / 1000, translation, atol=1e-5
    )
    assert candidate["depth_scale_factor"] == pytest.approx(1.025, abs=1e-5)
    assert candidate["depth_offset_m"] == pytest.approx(-0.006, abs=1e-5)
    held, _, _, _ = synthetic(6, seed=99)
    result = core.validate(candidate, held, tolerance_mm=0.1)
    assert result["plane_validation_passed"] and result["improved"]
    assert result["after"]["worst_group_rms_mm"] < 0.01
    assert not result["physical_edge_alignment_verified"]


def test_rigid_only_fit_and_bad_validation_are_not_silently_accepted():
    train, factory, _, _ = synthetic(scale=1, offset=0)
    candidate = core.solve(train, factory)
    held, _, _, _ = synthetic(5, scale=1, offset=0, seed=7)
    for o in held:
        o["plane_offset_m"] += 0.02
    result = core.validate(candidate, held, 5)
    assert not result["plane_validation_passed"]
    assert result["after"]["rms_mm"] > 19


def test_flat_parallel_poses_cannot_calibrate_full_transform():
    observations, factory, _, _ = synthetic()
    for o in observations:
        o["normal"] = [0, 0, 1]
    with pytest.raises(ValueError, match="姿态覆盖不足"):
        core.solve(observations, factory)
    with pytest.raises(ValueError, match="至少需要 8"):
        core.solve(observations[:2], factory)


def test_independent_group_minimum_and_duplicate_ordering():
    observations, factory, _, _ = synthetic()
    candidate = core.solve(observations, factory, fit_depth=True)
    with pytest.raises(ValueError, match="独立验证"):
        core.validate(candidate, observations[:2])
    corners = np.arange(108).reshape(54, 2)
    assert core.duplicate(corners[::-1], [dict(enabled=True, corners=corners.tolist())])


def workbench(tmp_path):
    intrinsics = {r: dict(sha256=r, data={}, path="test") for r in ("top", "wrist")}
    return Workbench(SimpleNamespace(), intrinsics, tmp_path)


def test_persistence_and_training_changes_invalidate_candidate(tmp_path):
    w = workbench(tmp_path)
    w.session["groups"] = [dict(id="one", role="top", split="train", enabled=True)]
    w.session["results"]["top"] = {"id": "old"}
    w.session["validations"]["top"] = {"candidate_id": "old"}
    w.perform("toggle", {"role": "top", "id": "one"})
    assert not w.session["groups"][0]["enabled"]
    assert "top" not in w.session["results"] and "top" not in w.session["validations"]
    restored = workbench(tmp_path)
    assert restored.session == w.session
    with pytest.raises(ValueError, match="无效会话"):
        w.load("../outside")


def test_validation_sample_does_not_change_fitted_candidate(tmp_path):
    w = workbench(tmp_path)
    w.session["groups"] = [dict(id="one", role="top", split="validation", enabled=True)]
    w.session["results"]["top"] = {"id": "candidate"}
    w.session["validations"]["top"] = {"candidate_id": "candidate"}
    w.perform("toggle", {"role": "top", "id": "one"})
    assert w.session["results"]["top"] == {"id": "candidate"}
    assert "top" not in w.session["validations"]


def test_observation_integrity(tmp_path):
    atomic_json(tmp_path / "data.json", {"normal": [0, 0, 1]})
    with pytest.raises(ValueError, match="记录已变化"):
        core.read_observation(
            tmp_path, {"observation_file": "data.json", "observation_sha256": "bad"}
        )


def test_capture_identity_and_profile_rejected():
    ref = {
        "data": {
            "role": "top",
            "capture_profile": {"rgb_serial": "a", "color_input_profile": {"fps": 15}},
            "image_size": [640, 480],
        }
    }
    frame = {
        "color": np.zeros((480, 640, 3), np.uint8),
        "metadata": dict(
            role="top",
            rgb_serial="a",
            color_input_profile={"fps": 15},
            alignment="disabled_native_sensor_grids",
        ),
    }
    core.check_capture(frame, ref)
    changed = copy.deepcopy(frame)
    changed["metadata"]["color_input_profile"]["fps"] = 30
    with pytest.raises(ValueError, match="彩色流参数"):
        core.check_capture(changed, ref)
    frame["metadata"]["alignment"] = "sdk_sw_d2c"
    with pytest.raises(ValueError, match="未对齐"):
        core.check_capture(frame, ref)


def test_workbench_solve_exports_reproducible_candidate(tmp_path):
    import hashlib

    w = workbench(tmp_path)
    observations, factory, _, _ = synthetic()
    for index, o in enumerate(observations):
        path = w.directory / f"observation-{index}.json"
        atomic_json(path, o)
        w.session["groups"].append(
            dict(
                id=str(index),
                role="top",
                split="train",
                enabled=True,
                observation_file=path.name,
                observation_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                parameters={"transform": factory},
            )
        )
    w.perform("solve", {"role": "top", "fit_depth": True})
    result = w.session["results"]["top"]
    exported = json.loads((w.directory / result["file"]).read_text())
    assert exported == result
    assert exported["transform_translation_unit"] == "mm"
    assert not exported["applied_to_experiment"]
    assert len(exported["group_ids"]) == 16


def edge_workbench(tmp_path, monkeypatch):
    import threading
    from tools.rgbd_calibration import app

    w = workbench(tmp_path)
    params = {"transform": {"test": 1}}
    w.session['results']['top'] = dict(id='candidate', native_camera_parameters=params)
    w.session['validations']['top'] = dict(candidate_id='candidate', plane_validation_passed=True)
    frame = dict(color=np.zeros((4, 4, 3), np.uint8), depth=np.ones((4, 4), np.uint16),
                 corners=None, metadata={'parameters': params}, scale_mm=1.0,
                 color_index=1, depth_index=1, stamp=1.0)
    w.live = SimpleNamespace(state=lambda: dict(role='top', running=True),
                             collect=lambda: [frame.copy() for _ in range(3)])
    monkeypatch.setattr(app.core, 'check_capture', lambda *_: None)
    monkeypatch.setattr(w, 'render_validation', lambda *args: 'results/comparison.jpg')
    class NoDelay:
        def __init__(self):
            self.event = threading.Event()
        def wait(self, seconds):
            return self.event.is_set()
        def is_set(self):
            return self.event.is_set()
        def set(self):
            self.event.set()
    w.batch_cancel = NoDelay()
    return w


def test_object_batch_accepts_no_corners_preserves_calibration(tmp_path, monkeypatch):
    w = edge_workbench(tmp_path, monkeypatch)
    candidates = copy.deepcopy(w.session['results'])
    validation = copy.deepcopy(w.session['validations'])
    w.perform('capture_edges', dict(role='top', count=2, interval=3, delay=0, label='box'))
    assert len(w.session['edge_groups']) == 2
    assert w.session['groups'] == []
    assert w.session['results'] == candidates and w.session['validations'] == validation
    assert w.edge_batch == dict(id=w.edge_batch['id'], total=2, completed=2, active=False)
    for g in w.session['edge_groups']:
        assert g['frame_count'] == 3 and len(g['raw_sha256']) == 6
        assert not g['physical_edge_alignment_verified']
        assert json.loads((w.directory / g['candidate_file']).read_text()) == candidates['top']
    assert workbench(tmp_path).session['edge_groups'] == w.session['edge_groups']


def test_object_batch_cancellation_preserves_completed_groups(tmp_path, monkeypatch):
    w = edge_workbench(tmp_path, monkeypatch)
    save = w.save
    def save_and_cancel():
        save()
        w.submit('cancel_edge_batch', {})
    monkeypatch.setattr(w, 'save', save_and_cancel)
    message = w.perform('capture_edges', dict(role='top', count=5, delay=0, interval=3))
    assert '保留 1 组' in message
    assert len(w.session['edge_groups']) == 1 and not w.edge_batch['active']


def test_object_batch_rejects_mismatched_candidate_and_bad_count(tmp_path, monkeypatch):
    w = edge_workbench(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match='组数'):
        w.perform('capture_edges', dict(role='top', count=0))
    w.session['results']['top']['native_camera_parameters'] = {'different': True}
    with pytest.raises(ValueError, match='原始相机参数'):
        w.perform('capture_edges', dict(role='top', delay=0))
    assert not w.session['edge_groups'] and not w.edge_batch['active']
