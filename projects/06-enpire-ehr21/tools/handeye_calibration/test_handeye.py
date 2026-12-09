"""Synthetic geometry and fake-feedback tests; no camera or CAN is opened."""
import json
import socket
import struct
import time
import tkinter as tk

import cv2
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from tools.camera_calibration.core import Board

from .core import board_pose, load_intrinsics, solve_top, solve_wrist
from .feedback import Receiver, decode, forward, stable_pose


def matrix(r, t):
    m = np.eye(4)
    m[:3, :3] = Rotation.from_rotvec(r).as_matrix()
    m[:3, 3] = t
    return m


def scenario(single_axis=False):
    rng = np.random.default_rng(12)
    x = matrix([0.2, -0.4, 0.1], [0.035, -0.02, 0.07])
    board = matrix([0.03, 0.1, -0.1], [0.4, 0.02, 0.1])
    samples = []
    for i in range(24):
        rv = [0, 0, i * .04] if single_axis else rng.normal(0, .4, 3)
        g = matrix(rv, rng.uniform(-.2, .3, 3))
        c = np.linalg.inv(x) @ np.linalg.inv(g) @ board
        samples.append({"T_base_link6": g.tolist(), "T_camera_board": c.tolist()})
    return x, board, samples


def test_transform_chain_and_top_direction():
    x, b, samples = scenario()
    solved = solve_wrist(samples)
    np.testing.assert_allclose(solved["T_link6_wrist"], x, atol=1e-9)
    np.testing.assert_allclose(solved["T_base_board"], b, atol=1e-9)
    top = matrix([2.6, .1, -.3], [.2, -.1, .8])
    observations = [{"T_camera_board": (np.linalg.inv(top) @ b).tolist()} for _ in range(5)]
    np.testing.assert_allclose(solve_top(observations, solved)["T_base_top"], top, atol=1e-9)


def test_degenerate_and_moved_board_rejected():
    with pytest.raises(ValueError, match="旋转覆盖"):
        solve_wrist(scenario(True)[2])
    samples = scenario()[2]
    samples[-1]["T_camera_board"][0][3] += .3
    with pytest.raises(ValueError, match="残差"):
        solve_wrist(samples)


def test_decode_signed_units_and_not_commands():
    frame = struct.pack("=IB3x8s", 0x2A5, 8, struct.pack(">ii", -90000, 45000))
    ident, values = decode(frame)
    assert ident == 0x2A5
    np.testing.assert_allclose(values, [-np.pi/2, np.pi/4])
    assert decode(struct.pack("=IB3x8s", 0x155, 8, bytes(8))) is None
    assert decode(frame[:8]) is None


def test_stationary_window_rejects_stale_and_motion():
    times = np.arange(8.9, 10.6, .01)
    history = [(t, np.zeros(6)) for t in times]
    q, timing = stable_pose(history, 10)
    assert timing["hardware_synchronized"] is False
    assert np.linalg.norm(q) == 0
    with pytest.raises(ValueError):
        stable_pose(history[:20], 10)
    moving = [(t, np.ones(6) * (t-9) * .1) for t in times]
    with pytest.raises(ValueError, match="未停稳"):
        stable_pose(moving, 10)


def test_full_fk_matches_existing_positions(calibration_station):
    from enpire.env.forge.piper.kinematics import PiperKinematics
    from tools.calibration_capture import CaptureConfig
    config = CaptureConfig.load(calibration_station)
    geometry = PiperKinematics(config.asset('urdf'), np.eye(4))
    np.testing.assert_allclose(forward(geometry, [0]*6)[:3, 3], [0, 0, .6])
    for q in ([0]*6, [.2, .3, -.2, .1, -.4, .2]):
        t = forward(geometry, q)
        np.testing.assert_allclose(t, geometry.link6(q), atol=1e-9)
        np.testing.assert_allclose(t[:3, :3].T @ t[:3, :3], np.eye(3), atol=1e-9)


def intrinsics(tmp_path, role):
    k = np.array([[480., 0, 320], [0, 481., 240], [0, 0, 1]])
    path = tmp_path / f"{role}.json"
    path.write_text(json.dumps({"role": role, "K": k.tolist(), "D": [0.]*5,
        "distortion_model": "opencv_pinhole_k1_k2_p1_p2_k3", "image_size": [640, 480],
        "board": {"columns": 9, "rows": 6, "square_mm": 19.5}, "source": "/dev/fake"}))
    return path


def test_pnp_metre_units_and_resolution(tmp_path):
    intr = load_intrinsics(intrinsics(tmp_path, "wrist"), "wrist")
    rv, tv = np.array([.2, -.3, .1]), np.array([-.06, -.04, .7])
    corners = cv2.projectPoints(Board().object_points(), rv, tv,
                               np.array(intr["data"]["K"]), np.zeros(5))[0]
    image = np.zeros((480, 640, 3), np.uint8)
    result, rms = board_pose(image, corners, intr)
    np.testing.assert_allclose(result[:3, 3], tv, atol=1e-6)
    assert rms < 1e-3
    with pytest.raises(ValueError, match="分辨率"):
        board_pose(image[:240], corners, intr)


def test_ui_save_restore_and_invalidation(tmp_path, calibration_station):
    from .app import App
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("No display")
    root.withdraw()
    app = App(root, tmp_path / "sessions", intrinsics(tmp_path, "wrist"), intrinsics(tmp_path, "top"), station=calibration_station)
    try:
        assert app.receiver is None and app.camera_thread is None
        app.ready.set(True)
        k = np.array(app.intrinsics["wrist"]["data"]["K"])
        corners = cv2.projectPoints(Board().object_points(), np.array([.2, .1, .1]),
                                  np.array([-.05, -.04, .7]), k, np.zeros(5))[0]
        app.frozen = {"image": np.zeros((480, 640, 3), np.uint8), "corners": corners,
            "stamp": time.monotonic(), "role": "wrist", "pose": np.eye(4),
            "joints_rad": [0.]*6, "timing": {"hardware_synchronized": False},
            "origin_selected": True, "source": "/dev/fake"}
        from tools.calibration_capture import metadata_for
        from tools.test_calibration_capture import fake_frame
        metadata = metadata_for(fake_frame(), app.capture_config, 'wrist', 9.5)
        app.frozen['capture_metadata'] = metadata
        app.origin_ok.set(True)
        app.save_sample()
        path = app.directory / "session.json"
        assert path.exists() and len(app.samples) == 1
        assert (app.directory / app.samples[0]["image"]).exists()
        app.results = {"wrist": {}, "top": {}}
        app.tree.selection_set(app.samples[0]["id"])
        app.toggle()
        assert not app.results and not app.samples[0]["enabled"]
        app.samples = []
        app.restore(path)
        assert len(app.samples) == 1 and not app.ready.get()
        assert app.samples[0]["capture_metadata"] == metadata
        assert app.receiver is None
    finally:
        app.close()


def test_receive_only_filter_and_three_packet_assembly(monkeypatch):
    receiver = Receiver("fake_can")
    frames = iter([struct.pack("=IB3x8s", i, 8, struct.pack(">ii", -1000, 2000))
                   for i in (0x2A5, 0x2A6, 0x2A7)])

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def setsockopt(self, level, name, value):
            pairs = list(struct.iter_unpack("=II", value))
            assert [i for i, _ in pairs] == [0x2A5, 0x2A6, 0x2A7]
            # CAN_ERR_FLAG must not be in the ordinary data-frame mask.
            assert all(mask == 0xC00007FF for _, mask in pairs)

        def settimeout(self, value):
            pass

        def bind(self, interface):
            assert interface == ("fake_can",)

        def recv(self, size):
            try:
                return next(frames)
            except StopIteration:
                receiver.stop.set()
                raise socket.timeout()

    monkeypatch.setattr(socket, "socket", lambda *args: FakeSocket())
    receiver.run()
    assert receiver.error is None
    assert len(receiver.snapshot()) == 1
    np.testing.assert_allclose(receiver.snapshot()[0][1], np.deg2rad([-1, 2] * 3))
