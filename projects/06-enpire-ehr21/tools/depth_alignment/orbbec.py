"""Lazy ctypes adapter for official Orbbec SDK v1 C API (1.10.37 headers).

No library or context is loaded on import. Only scan() and capture() access
hardware, and the UI calls those exclusively after an explicit confirmation.
"""

import ctypes as C
import warnings
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

from .core import Frame

# v1 ObTypes.h: Y11/Y12 are unpacked into uint16 by the SDK by default.
DEPTH_FORMATS = {8: "Y16", 11: "Y11", 12: "Y12"}


class Intrinsic(C.Structure):
    _pack_ = 1
    _fields_ = [(k, C.c_float) for k in ("fx", "fy", "cx", "cy")] + [
        ("width", C.c_int16),
        ("height", C.c_int16),
    ]


class Distortion(C.Structure):
    _pack_ = 1
    _fields_ = [(k, C.c_float) for k in ("k1", "k2", "k3", "k4", "k5", "k6", "p1", "p2")]


class Transform(C.Structure):
    _pack_ = 1
    _fields_ = [("rot", C.c_float * 9), ("trans", C.c_float * 3)]


class CameraParam(C.Structure):
    _pack_ = 1
    _fields_ = [
        ("depthIntrinsic", Intrinsic),
        ("rgbIntrinsic", Intrinsic),
        ("depthDistortion", Distortion),
        ("rgbDistortion", Distortion),
        ("transform", Transform),
        ("isMirrored", C.c_bool),
    ]


def struct_dict(value):
    if isinstance(value, C.Structure):
        return {name: struct_dict(getattr(value, name)) for name, *_ in value._fields_}
    if isinstance(value, C.Array):
        return list(value)
    return value


def library_path(location):
    path = Path(location).expanduser()
    candidates = (
        [path]
        if path.is_file()
        else [
            folder / name
            for folder in (path / "SDK/lib", path / "lib", path)
            for name in ("libOrbbecSDK.so.1.10.37", "libOrbbecSDK.so.1.10", "libOrbbecSDK.so")
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            with candidate.open("rb") as stream:
                if stream.read(4) == b"\x7fELF":
                    return candidate.resolve()
    raise ValueError("请选择官方 Linux Orbbec SDK v1 目录或真实的 libOrbbecSDK.so 文件")


class API:
    def __init__(self, location):
        self.lib = C.CDLL(str(library_path(location)))
        p, u, i, s = C.c_void_p, C.c_uint32, C.c_int, C.c_char_p
        self.lib.ob_get_major_version.restype = i
        self.lib.ob_get_major_version.argtypes = []
        if self.lib.ob_get_major_version() != 1:
            raise ValueError("Dabai DC1 适配器要求 Orbbec SDK v1，不接受 v2")
        self.version = []
        for part in ("major", "minor", "patch"):
            fn = getattr(self.lib, f"ob_get_{part}_version")
            fn.argtypes, fn.restype = [], i
            self.version.append(fn())
        self.version = ".".join(map(str, self.version))
        signatures = {
            "ob_create_context": (p, []),
            "ob_delete_context": (None, [p]),
            "ob_query_device_list": (p, [p]),
            "ob_delete_device_list": (None, [p]),
            "ob_device_list_device_count": (u, [p]),
            "ob_device_list_get_device_name": (s, [p, u]),
            "ob_device_list_get_device_uid": (s, [p, u]),
            "ob_device_list_get_device_serial_number": (s, [p, u]),
            "ob_device_list_get_device_by_uid": (p, [p, s]),
            "ob_delete_device": (None, [p]),
            "ob_create_pipeline_with_device": (p, [p]),
            "ob_delete_pipeline": (None, [p]),
            "ob_pipeline_get_stream_profile_list": (p, [p, i]),
            "ob_get_d2c_depth_profile_list": (p, [p, p, i]),
            "ob_stream_profile_list_count": (u, [p]),
            "ob_stream_profile_list_get_profile": (p, [p, i]),
            "ob_delete_stream_profile_list": (None, [p]),
            "ob_delete_stream_profile": (None, [p]),
            "ob_stream_profile_format": (i, [p]),
            "ob_video_stream_profile_width": (u, [p]),
            "ob_video_stream_profile_height": (u, [p]),
            "ob_video_stream_profile_fps": (u, [p]),
            "ob_create_config": (p, []),
            "ob_delete_config": (None, [p]),
            "ob_config_enable_stream": (None, [p, p]),
            "ob_config_set_align_mode": (None, [p, i]),
            "ob_config_set_depth_scale_require": (None, [p, C.c_bool]),
            "ob_pipeline_enable_frame_sync": (None, [p]),
            "ob_pipeline_start_with_config": (None, [p, p]),
            "ob_pipeline_stop": (None, [p]),
            "ob_pipeline_get_camera_param": (CameraParam, [p]),
            "ob_pipeline_wait_for_frameset": (p, [p, u]),
            "ob_frameset_depth_frame": (p, [p]),
            "ob_frameset_color_frame": (p, [p]),
            "ob_delete_frame": (None, [p]),
            "ob_frame_format": (i, [p]),
            "ob_frame_data": (p, [p]),
            "ob_frame_data_size": (u, [p]),
            "ob_video_frame_width": (u, [p]),
            "ob_video_frame_height": (u, [p]),
            "ob_frame_index": (C.c_uint64, [p]),
            "ob_frame_time_stamp_us": (C.c_uint64, [p]),
            "ob_frame_system_time_stamp_us": (C.c_uint64, [p]),
            "ob_depth_frame_get_value_scale": (C.c_float, [p]),
        }
        for name, (restype, arguments) in signatures.items():
            fn = getattr(self.lib, name)
            fn.restype, fn.argtypes = restype, arguments + [C.POINTER(p)]
        self.lib.ob_error_message.restype = s
        self.lib.ob_error_message.argtypes = [p]
        self.lib.ob_delete_error.restype = None
        self.lib.ob_delete_error.argtypes = [p]

    def call(self, name, *args):
        error = C.c_void_p()
        value = getattr(self.lib, name)(*args, C.byref(error))
        if error.value:
            try:
                message = self.lib.ob_error_message(error)
                raise RuntimeError(
                    f"{name}: {(message or b'unknown SDK error').decode(errors='replace')}"
                )
            finally:
                self.lib.ob_delete_error(error)
        return value

    def release(self, name, handle):
        if handle:
            try:
                self.call(name, handle)
            except Exception as error:
                warnings.warn(f"SDK 资源释放失败: {error}", RuntimeWarning, stacklevel=2)

    def own(self, stack, creator, destructor, *args):
        value = self.call(creator, *args)
        if not value:
            raise RuntimeError(f"{creator} 返回空对象")
        stack.callback(self.release, destructor, value)
        return value


def devices(api, listing):
    result = []
    for index in range(api.call("ob_device_list_device_count", listing)):
        row = {}
        for key, suffix in (("name", "name"), ("uid", "uid"), ("serial", "serial_number")):
            value = api.call("ob_device_list_get_device_" + suffix, listing, index)
            row[key] = (value or b"").decode(errors="replace")
        if not row["uid"]:
            raise RuntimeError("SDK 未提供稳定设备 UID，不能按不稳定序号打开设备")
        result.append(row)
    return result


def scan(location):
    api = API(location)
    with ExitStack() as stack:
        context = api.own(stack, "ob_create_context", "ob_delete_context")
        listing = api.own(stack, "ob_query_device_list", "ob_delete_device_list", context)
        return devices(api, listing)


def profiles(api, stack, listing):
    result = []
    for index in range(api.call("ob_stream_profile_list_count", listing)):
        profile = api.own(
            stack, "ob_stream_profile_list_get_profile", "ob_delete_stream_profile", listing, index
        )
        info = {
            key: api.call(name, profile)
            for key, name in (
                ("width", "ob_video_stream_profile_width"),
                ("height", "ob_video_stream_profile_height"),
                ("fps", "ob_video_stream_profile_fps"),
                ("format", "ob_stream_profile_format"),
            )
        }
        result.append((profile, info))
    return result


def select_pair(api, stack, pipeline):
    listing = api.own(
        stack, "ob_pipeline_get_stream_profile_list", "ob_delete_stream_profile_list", pipeline, 2
    )
    colors = [
        row
        for row in profiles(api, stack, listing)
        if row[1]["width"] == 640 and row[1]["height"] == 480 and row[1]["format"] in (5, 22, 23)
    ]
    colors.sort(key=lambda row: (abs(row[1]["fps"] - 15), row[1]["format"] != 5))
    for color, color_info in colors:
        depth_list = api.own(
            stack,
            "ob_get_d2c_depth_profile_list",
            "ob_delete_stream_profile_list",
            pipeline,
            color,
            2,
        )
        depths = [
            row
            for row in profiles(api, stack, depth_list)
            if row[1]["format"] in DEPTH_FORMATS and row[1]["fps"] == color_info["fps"]
        ]
        depths.sort(key=lambda row: -row[1]["width"] * row[1]["height"])
        if depths:
            return color, color_info, depths[0][0], depths[0][1]
    raise RuntimeError(
        "没有 640×480 彩色 + 同帧率 Y16/Y11/Y12 深度的软件 D2C 支持组合；未启动视频流"
    )


def frame_bytes(api, frame):
    size = api.call("ob_frame_data_size", frame)
    pointer = api.call("ob_frame_data", frame)
    if not pointer or not 0 < size <= 64 * 1024 * 1024:
        raise ValueError("SDK 图像缓冲区无效")
    return C.string_at(pointer, size)


def decode_depth(data, fmt, height, width):
    if fmt not in DEPTH_FORMATS:
        raise ValueError(f"不支持的 SDK 深度格式 {fmt}")
    if height <= 0 or width <= 0 or len(data) != height * width * 2:
        raise ValueError("SDK 深度缓冲区不是每像素 2 字节的已解包数据，拒绝猜测编码")
    return np.frombuffer(data, dtype="<u2").reshape(height, width).astype(np.uint16, copy=True)


def read_frame(api, color, depth, metadata):
    def size(handle):
        return api.call("ob_video_frame_height", handle), api.call("ob_video_frame_width", handle)

    ch, cw = size(color)
    dh, dw = size(depth)
    raw = np.frombuffer(frame_bytes(api, color), dtype=np.uint8)
    fmt = api.call("ob_frame_format", color)
    if fmt == 5:
        bgr = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    elif fmt in (22, 23):
        bgr = raw.reshape(ch, cw, 3).copy()
        if fmt == 22:
            bgr = cv2.cvtColor(bgr, cv2.COLOR_RGB2BGR)
    else:
        raise ValueError(f"不支持彩色帧格式 {fmt}")
    if bgr is None or bgr.shape != (ch, cw, 3) or (ch, cw) != (480, 640):
        raise ValueError("SDK 实际彩色图尺寸不符合 640×480 配置")
    depth_format = api.call("ob_frame_format", depth)
    z = decode_depth(frame_bytes(api, depth), depth_format, dh, dw)
    meta = dict(metadata)
    meta["depth_output_format"] = DEPTH_FORMATS[depth_format]
    meta["depth_storage"] = "sdk_unpacked_uint16"
    for prefix, handle in (("color", color), ("depth", depth)):
        meta[prefix + "_host_timestamp_us"] = api.call("ob_frame_system_time_stamp_us", handle)
        meta[prefix + "_device_timestamp_us"] = api.call("ob_frame_time_stamp_us", handle)
        meta[prefix + "_index"] = api.call("ob_frame_index", handle)
    c, d = meta["color_host_timestamp_us"], meta["depth_host_timestamp_us"]
    meta["host_arrival_gap_ms"] = abs(c - d) / 1000 if c and d else None
    meta["received_at"] = datetime.now(timezone.utc).isoformat()
    result = Frame(bgr, z, api.call("ob_depth_frame_get_value_scale", depth), meta)
    result.validate()
    return result


def request_frame_sync(api, pipeline):
    try:
        api.call("ob_pipeline_enable_frame_sync", pipeline)
        return True
    except RuntimeError as error:
        if "does not support frame sync" not in str(error).lower():
            raise
        return False


def capture(location, selected, stop, publish):
    """Blocking worker, bounded frame waits; all resources remain on this thread."""
    api = API(location)
    with ExitStack() as stack:
        context = api.own(stack, "ob_create_context", "ob_delete_context")
        listing = api.own(stack, "ob_query_device_list", "ob_delete_device_list", context)
        matches = [device for device in devices(api, listing) if device["uid"] == selected["uid"]]
        if len(matches) != 1 or matches[0]["serial"] != selected["serial"]:
            raise RuntimeError("设备已改变或被拔出，请重新扫描并确认角色")
        device = api.own(
            stack,
            "ob_device_list_get_device_by_uid",
            "ob_delete_device",
            listing,
            selected["uid"].encode(),
        )
        pipeline = api.own(stack, "ob_create_pipeline_with_device", "ob_delete_pipeline", device)
        with ExitStack() as setup:
            color, ci, depth, di = select_pair(api, setup, pipeline)
            config = api.own(setup, "ob_create_config", "ob_delete_config")
            api.call("ob_config_enable_stream", config, color)
            api.call("ob_config_enable_stream", config, depth)
            api.call("ob_config_set_align_mode", config, 2)
            api.call("ob_config_set_depth_scale_require", config, True)
            sync_enabled = request_frame_sync(api, pipeline)
            if stop.is_set():
                return
            # Also attempt stop if SDK throws halfway through startup.
            setup.callback(api.release, "ob_pipeline_stop", pipeline)
            api.call("ob_pipeline_start_with_config", pipeline, config)
            params = struct_dict(api.call("ob_pipeline_get_camera_param", pipeline))
            metadata = {
                "alignment": "sdk_sw_d2c",
                "source": "orbbec_sdk_v1",
                "sdk_version": api.version,
                "device": matches[0],
                "color_input_profile": ci,
                "depth_input_profile": di,
                "sdk_post_d2c_camera_parameters": params,
                "sdk_transform_translation_unit": "mm",
                "depth_scale_require": True,
                "frame_sync_requested": True,
                "frame_sync_enabled": sync_enabled,
                "hardware_sync_verified": False,
                "measured_rgb_intrinsics_applied": False,
            }
            while not stop.is_set():
                with ExitStack() as frames:
                    frameset = api.call("ob_pipeline_wait_for_frameset", pipeline, 200)
                    if not frameset:
                        continue
                    frames.callback(api.release, "ob_delete_frame", frameset)
                    color = api.call("ob_frameset_color_frame", frameset)
                    if color:
                        frames.callback(api.release, "ob_delete_frame", color)
                    depth = api.call("ob_frameset_depth_frame", frameset)
                    if depth:
                        frames.callback(api.release, "ob_delete_frame", depth)
                    if color and depth:
                        publish(read_frame(api, color, depth, metadata))
