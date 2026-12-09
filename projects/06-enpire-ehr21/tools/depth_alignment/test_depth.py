"""Offline tests only. No test creates a real Orbbec context."""

import ctypes
import json
from contextlib import ExitStack

import numpy as np
import pytest

from . import core, orbbec


def test_units_holes_and_neighbor_do_not_replace_center():
    frame = core.demo_frame()
    frame.scale_mm = 0.1
    value = core.measure(frame, 320, 200)
    assert value["center_z_m"] == pytest.approx(0.07)
    frame.depth[200, 320] = 0
    value = core.measure(frame, 320, 200)
    assert value["center_z_m"] is None
    assert value["neighbor_median_z_m"] == pytest.approx(0.07)
    assert value["neighbor_valid_count"] == 24
    assert np.isnan(frame.meters()[200, 320])
    assert core.measure(frame, 0, 0)["neighbor_total_count"] == 9


def test_shape_mismatch_is_rejected_not_resized():
    frame = core.demo_frame()
    frame.depth = frame.depth[::2, ::2]
    with pytest.raises(ValueError, match="不能以缩放代替对齐"):
        core.render(frame)


def test_overlay_does_not_invent_depth_at_holes():
    frame = core.demo_frame()
    color, depth, overlay, edges = core.render(frame)
    assert not depth[225, 320].any()
    np.testing.assert_array_equal(overlay[225, 320], color[225, 320])
    np.testing.assert_array_equal(edges[140, 170], (0, 255, 0))
    shifted = core.render(core.demo_frame(18))[3]
    np.testing.assert_array_equal(shifted[140, 188], (0, 255, 0))
    with pytest.raises(ValueError):
        core.render(frame, near=2, far=0.2)


def test_letterbox_click():
    assert core.image_pixel(5, 100, (10, 20, 320, 240), (480, 640)) is None
    assert core.image_pixel(330, 30, (10, 20, 320, 240), (480, 640)) is None
    assert core.image_pixel(170, 140, (10, 20, 320, 240), (480, 640)) == (320, 240)


def test_snapshot_roundtrip_and_provenance(tmp_path):
    frame = core.demo_frame(18)
    frame.scale_mm = 0.25
    path = core.save_snapshot(tmp_path, "top", frame, review={"verdict": "观察到偏移"})
    restored, metadata = core.load_snapshot(path)
    np.testing.assert_array_equal(restored.depth, frame.depth)
    np.testing.assert_array_equal(restored.color, frame.color)
    np.testing.assert_allclose(
        np.load(path / "depth_d2c_m.npy", allow_pickle=False), frame.meters()
    )
    assert metadata["frame"]["source"] == "simulation"
    assert metadata["depth_scale_mm_per_unit"] == 0.25
    assert metadata["robot_extrinsics_calibrated"] is False
    assert metadata["review"]["verdict"] == "观察到偏移"
    frame.metadata["role"] = "top"
    with pytest.raises(ValueError, match="角色"):
        core.save_snapshot(tmp_path, "wrist", frame)


def test_reference_role_and_resolution(tmp_path):
    path = tmp_path / "intrinsics.json"
    data = {
        "role": "top",
        "image_size": [640, 480],
        "K": [[480, 0, 320], [0, 480, 240], [0, 0, 1]],
        "D": [0] * 5,
    }
    path.write_text(json.dumps(data))
    assert core.load_reference(path, "top")["usage"] == "reference_only_not_applied_to_sdk_d2c"
    with pytest.raises(ValueError, match="角色"):
        core.load_reference(path, "wrist")
    data["image_size"] = [1280, 720]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="640"):
        core.load_reference(path, "top")


def test_v1_packed_camera_parameter_abi():
    # Official v1 ObTypes.h declares #pragma pack(push, 1).
    assert ctypes.sizeof(orbbec.Intrinsic) == 20
    assert ctypes.sizeof(orbbec.Distortion) == 32
    assert ctypes.sizeof(orbbec.Transform) == 48
    assert ctypes.sizeof(orbbec.CameraParam) == 153
    assert orbbec.CameraParam.transform.offset == 104
    assert orbbec.CameraParam.isMirrored.offset == 152


@pytest.mark.parametrize("depth_format", [8, 11, 12])
def test_frame_decode_and_timestamp_semantics(depth_format):
    color = np.zeros((480, 640, 3), np.uint8)
    color[:, :, 0] = 90
    depth = np.full((480, 640), 2500, np.uint16)
    buffers = {
        1: ctypes.create_string_buffer(color.tobytes()),
        2: ctypes.create_string_buffer(depth.tobytes()),
    }

    class FakeAPI:
        def call(self, name, handle):
            return {
                "ob_video_frame_height": 480,
                "ob_video_frame_width": 640,
                "ob_frame_data_size": len(buffers[handle]) - 1,
                "ob_frame_data": ctypes.addressof(buffers[handle]),
                "ob_frame_format": 22 if handle == 1 else depth_format,
                "ob_frame_system_time_stamp_us": 1000000 + handle * 5000,
                "ob_frame_time_stamp_us": 900000 if handle == 1 else 3,
                "ob_frame_index": 4,
                "ob_depth_frame_get_value_scale": 0.1,
            }[name]

    frame = orbbec.read_frame(FakeAPI(), 1, 2, {"alignment": "sdk_sw_d2c"})
    assert frame.metadata["host_arrival_gap_ms"] == 5
    assert frame.metadata["depth_device_timestamp_us"] == 3
    assert frame.meters()[100, 100] == pytest.approx(0.25)
    np.testing.assert_array_equal(frame.color[100, 100], [0, 0, 90])


def test_scan_resources_released_on_error(monkeypatch):
    calls = []

    class FakeAPI(orbbec.API):
        def __init__(self, _):
            pass

        def call(self, name, *args):
            calls.append(name)
            if name == "ob_device_list_device_count":
                raise RuntimeError("fake device failure")
            return 1

    monkeypatch.setattr(orbbec, "API", FakeAPI)
    with pytest.raises(RuntimeError, match="fake"):
        orbbec.scan("unused")
    assert calls[-2:] == ["ob_delete_device_list", "ob_delete_context"]


@pytest.mark.parametrize("depth_format", [8, 11, 12])
def test_pair_selection_checks_d2c_support_and_fps(monkeypatch, depth_format):
    class FakeAPI:
        def own(self, stack, name, destructor, *args):
            return "color" if name == "ob_pipeline_get_stream_profile_list" else "depth"

    values = {
        "color": [(1, {"width": 640, "height": 480, "format": 5, "fps": 15})],
        "depth": [
            (2, {"width": 640, "height": 400, "format": 8, "fps": 30}),
            (3, {"width": 640, "height": 400, "format": depth_format, "fps": 15}),
        ],
    }
    monkeypatch.setattr(orbbec, "profiles", lambda api, stack, listing: values[listing])
    with ExitStack() as stack:
        result = orbbec.select_pair(FakeAPI(), stack, 99)
    assert result[0] == 1 and result[2] == 3


def test_ui_offline_start_and_cancel_never_access_sdk(monkeypatch, tmp_path):
    import tkinter as tk

    from . import app

    def forbidden(*args, **kwargs):
        pytest.fail("offline UI accessed hardware")

    monkeypatch.setattr(orbbec, "API", forbidden)
    monkeypatch.setattr(orbbec, "scan", forbidden)
    monkeypatch.setattr(orbbec, "capture", forbidden)
    monkeypatch.setattr(orbbec, "library_path", lambda _: tmp_path / "fake.so")
    monkeypatch.setattr(app.messagebox, "askyesno", lambda *a, **k: False)
    try:
        root = tk.Tk()
    except tk.TclError as error:
        pytest.skip(str(error))
    root.withdraw()
    ui = app.App(root)
    try:
        root.update()
        assert ui.current is None and ui.worker is None
        ui.scan()
        ui.devices = [{"name": "fake", "uid": "fake-uid", "serial": "fake-serial"}]
        ui.device_combo["values"] = ("fake",)
        ui.device_combo.current(0)
        ui.connect()
        assert ui.worker is None
        ui.demo(18)
        root.update()
        assert ui.current.metadata["source"] == "simulation"
    finally:
        ui.close()


def test_capture_failure_stops_before_releasing_config(monkeypatch):
    import threading

    calls = []
    selected = {"name": "fake", "uid": "fake-uid", "serial": "fake-serial"}

    class FakeAPI(orbbec.API):
        version = "1.10.37"

        def __init__(self, _):
            pass

        def call(self, name, *args):
            calls.append(name)
            if name == "ob_pipeline_get_camera_param":
                return orbbec.CameraParam()
            if name == "ob_pipeline_wait_for_frameset":
                raise RuntimeError("fake frame error")
            return 1

    monkeypatch.setattr(orbbec, "API", FakeAPI)
    monkeypatch.setattr(orbbec, "devices", lambda *args: [selected])
    monkeypatch.setattr(orbbec, "select_pair", lambda *args: (1, {}, 2, {}))
    with pytest.raises(RuntimeError, match="fake frame error"):
        orbbec.capture("unused", selected, threading.Event(), lambda frame: None)
    stop = calls.index("ob_pipeline_stop")
    assert stop < calls.index("ob_delete_config") < calls.index("ob_delete_pipeline")
    assert calls[-3:] == ["ob_delete_device", "ob_delete_device_list", "ob_delete_context"]


def test_connect_clears_demo_before_failure_dialog(monkeypatch):
    import tkinter as tk
    from types import SimpleNamespace

    from . import app

    def forbidden(*args, **kwargs):
        pytest.fail("regression test must not access hardware")

    monkeypatch.setattr(orbbec, "API", forbidden)
    monkeypatch.setattr(orbbec, "capture", forbidden)
    monkeypatch.setattr(app.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(app.messagebox, "showerror", lambda *a, **k: None)
    try:
        root = tk.Tk()
    except tk.TclError as error:
        pytest.skip(str(error))
    root.withdraw()
    ui = app.App(root)
    try:
        ui.demo(0)
        assert all(canvas.find_all() for canvas in ui.canvases)
        ui.devices = [{"name": "fake", "uid": "fake", "serial": "fake"}]
        ui.device_combo["values"] = ("fake",)
        ui.device_combo.current(0)
        monkeypatch.setattr(ui, "_start", lambda action: None)
        ui.connect()
        assert ui.current is None
        assert not ui.boxes and not ui.photos
        assert not any(canvas.find_all() for canvas in ui.canvases)
        assert "尚未收到" in ui.mode_label.cget("text")
        ui.worker = SimpleNamespace(is_alive=lambda: False)
        ui.events.put(("error", "fake OB_USB_STATUS_ACCESS"))
        root.after_cancel(ui.timer)
        ui._poll()
        assert not ui.live and ui.worker is None
        assert "OB_USB_STATUS_ACCESS" in ui.status.get()
        assert ui.stats.get() == "尚无图像"
        assert not any(canvas.find_all() for canvas in ui.canvases)
    finally:
        ui.close()


@pytest.mark.parametrize("depth_format", [11, 12])
def test_reject_packed_depth_buffer(depth_format):
    with pytest.raises(ValueError, match="每像素 2 字节"):
        orbbec.decode_depth(bytes(640 * 400 * depth_format // 8), depth_format, 400, 640)


def test_optional_sync_only_ignores_explicit_unsupported():
    class FakeAPI:
        message = "Current device does not support frame sync!"

        def call(self, *args):
            raise RuntimeError(self.message)

    api = FakeAPI()
    assert orbbec.request_frame_sync(api, 1) is False
    api.message = "USB transport error"
    with pytest.raises(RuntimeError, match="USB"):
        orbbec.request_frame_sync(api, 1)
