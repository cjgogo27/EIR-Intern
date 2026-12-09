"""Offline tests. No device is opened; all observations are synthetic."""

import queue
import threading

import cv2
import numpy as np
import pytest

from .core import Board, Session, detect


def observations(board, count=30):
    rng = np.random.default_rng(821)
    K = np.array([[670.0, 0.0, 321.0], [0.0, 665.0, 239.0], [0.0, 0.0, 1.0]])
    D = np.array([-0.08, 0.03, 0.001, -0.001, 0.01])
    for i in range(count):
        rvec = rng.uniform([-0.65, -0.65, -0.4], [0.65, 0.65, 0.4])
        tvec = rng.uniform([-0.14, -0.105, 0.44], [0.015, 0.01, 0.78])
        points, _ = cv2.projectPoints(board.object_points(), rvec, tvec, K, D)
        points += rng.normal(0, 0.015, points.shape).astype(np.float32)
        yield K, D, points, "train" if i < 24 else "validation"


def test_recovers_metric_intrinsics_and_validates_holdout(tmp_path):
    session = Session(tmp_path / "top", "top", Board())
    image = np.zeros((480, 640, 3), np.uint8)
    for K, D, points, split in observations(session.board):
        session.add(image, points, split)
    result = session.calibrate()
    assert result["train_count"] == 24
    assert result["validation_count"] == 6
    assert result["rms_px"] < 0.04
    assert result["validation_rms_px"] < 0.05
    assert np.allclose(result["K"], K, atol=1.2)
    assert result["board"]["square_mm"] == 19.5
    assert result["camera_mount"] == "eye_to_hand"
    assert result["extrinsics_calibrated"] is False
    assert len(result["D"]) == 5
    # Held-out points cannot influence the fitted K or D.
    original_K = np.array(result["K"])
    for sample in session.samples[24:]:
        sample["corners"] = (np.array(sample["corners"]) + [9, -4]).tolist()
    rerun = session.calibrate()
    assert np.array_equal(original_K, rerun["K"])
    assert np.array_equal(result["D"], rerun["D"])


def test_wrong_resolution_duplicate_and_incomplete_board_rejected(tmp_path):
    session = Session(tmp_path, "top", Board())
    points = next(observations(session.board))[2]
    image = np.zeros((480, 640, 3), np.uint8)
    session.add(image, points)
    with pytest.raises(ValueError, match="几乎相同"):
        session.add(image, points[::-1])
    with pytest.raises(ValueError, match="尺寸"):
        session.add(np.zeros((720, 1280, 3), np.uint8), points)
    with pytest.raises(ValueError, match="完整棋盘"):
        session.add(image, None)
    assert len(session.samples) == 1


def test_resume_and_invalidate_results_without_deleting_images(tmp_path):
    session = Session(tmp_path, "wrist", Board())
    image = np.zeros((480, 640, 3), np.uint8)
    for _, _, points, split in observations(session.board, 15):
        session.add(image, points, split)
    session.calibrate()
    loaded = Session.load(tmp_path / "session.json")
    assert loaded.role == "wrist" and loaded.board == Board()
    assert len(loaded.samples) == 15 and loaded.result is None
    loaded.toggle(0)
    assert not (tmp_path / "intrinsics.json").exists()
    assert len(list(tmp_path.glob("intrinsics_superseded_*.json"))) == 1
    assert all((tmp_path / sample["file"]).exists() for sample in loaded.samples)


def test_insufficient_training_not_satisfied_by_validation(tmp_path):
    session = Session(tmp_path, "top", Board())
    image = np.zeros((480, 640, 3), np.uint8)
    for _, _, points, _ in observations(session.board, 15):
        session.add(image, points, "validation")
    with pytest.raises(ValueError, match="至少需要 12"):
        session.calibrate()


def test_default_board_metric_dimensions_and_detection():
    board = Board()
    assert board.object_points().shape == (54, 3)
    assert np.allclose(board.object_points()[-1], [8 * 0.0195, 5 * 0.0195, 0])
    image = np.full((450, 600, 3), 255, np.uint8)
    for row in range(7):
        for col in range(10):
            if (row + col) % 2 == 0:
                image[50 + row * 45 : 50 + (row + 1) * 45, 60 + col * 45 : 60 + (col + 1) * 45] = 0
    corners = detect(image, board)
    assert corners is not None and len(corners) == 54


def test_capture_worker_releases_device_on_read_failure():
    from .app import camera_worker

    class FakeCapture:
        released = False

        def isOpened(self):
            return True

        def set(self, *_):
            return True

        def read(self):
            return False, None

        def release(self):
            self.released = True

    capture = FakeCapture()
    mailbox = queue.Queue(maxsize=1)
    camera_worker(
        "fake", 640, 480, 15, Board(), threading.Event(), mailbox, factory=lambda *_: capture
    )
    assert capture.released
    assert mailbox.get()[0] == "error"


@pytest.mark.parametrize("board_args", [(9, 6, 0), (9, 6, float("nan")), (1, 6, 19.5)])
def test_invalid_board_rejected(board_args):
    with pytest.raises(ValueError):
        Board(*board_args)
