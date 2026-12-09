"""Optional desktop integration checks; VideoCapture is forbidden throughout."""

import tkinter as tk
from tkinter import messagebox

import cv2
import pytest

from .app import App


def test_startup_switch_and_cancel_do_not_open_hardware(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected hardware access")

    monkeypatch.setattr(cv2, "VideoCapture", forbidden)
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"No desktop display: {exc}")
    root.withdraw()
    app = App(root, tmp_path)
    try:
        root.update()
        assert app.camera_thread is None
        assert str(app.capture_button["state"]) == "disabled"
        assert app.source.get() == ""
        assert "眼在手外" in app.mount_text.get()
        app.role.set("wrist")
        app.activate_role()
        root.update()
        assert "眼在手上" in app.mount_text.get()
        assert app.session.board.square_mm == 19.5
        # This path only satisfies the UI's existence check. The cancelled
        # approval must never pass it to VideoCapture.
        app.source.set("/dev/null")
        monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: False)
        app.connect()
        assert app.camera_thread is None
        assert app.session.source == "offline"
    finally:
        app.close()


def test_sdk_station_startup_and_role_binding(tmp_path, monkeypatch, calibration_station):
    def forbidden(*args, **kwargs):
        raise AssertionError('Unexpected hardware access')

    monkeypatch.setattr(cv2, 'VideoCapture', forbidden)
    monkeypatch.setattr('enpire.env.forge.piper.camera.DabaiCamera', forbidden)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip('No display')
    root.withdraw()
    app = App(root, tmp_path / 'sdk', station=calibration_station)
    try:
        assert app.source.get() == 'orbbec-sdk://FAKE_TOP'
        app.role.set('wrist')
        app.activate_role()
        assert app.source.get() == 'orbbec-sdk://FAKE_WRIST'
        app.refresh_controls()
        assert str(app.device_combo['state']) == 'disabled'
        assert app.camera_thread is None
        monkeypatch.setattr(messagebox, 'askyesno', lambda *a, **k: False)
        app.connect()
        assert app.camera_thread is None
    finally:
        app.close()


@pytest.mark.parametrize('sdk_metadata', [False, True])
def test_live_frame_reaches_preview_and_next_poll(tmp_path, calibration_station, sdk_metadata):
    import time
    from types import SimpleNamespace

    import numpy as np

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip('No display')
    root.withdraw()
    app = App(root, tmp_path / 'live', station=calibration_station)
    try:
        app.camera_thread = SimpleNamespace(is_alive=lambda: True)
        app.stop.clear()
        image = np.full((480, 640, 3), 125, dtype=np.uint8)
        frame = (image, None, time.monotonic(), 1)
        if sdk_metadata:
            frame += ({'capture_profile': {'backend': 'orbbec_sdk_v1'}},)
        app.mailbox.put_nowait(('frame', frame))
        app.poll()
        assert app.display_image is not None
        assert app.tk_image is not None
        assert '640×480' in app.status.get()
        # Feed another frame and exercise Tk's scheduled callback, not a direct call.
        app.mailbox.put_nowait(('frame', (image, None, time.monotonic(), 2) + frame[4:]))
        deadline = time.monotonic() + .5
        while app.live[3] != 2 and time.monotonic() < deadline:
            root.update()
            time.sleep(.01)
        assert app.live[3] == 2
    finally:
        app.camera_thread = None
        app.close()
