"""Native camera worker using the project's official Orbbec API adapter."""

import time
from contextlib import ExitStack

import cv2
import numpy as np

from enpire.env.forge.piper.camera import select_device
from enpire.env.forge.piper.orbbec.sdk import (
    API,
    decode_depth,
    devices,
    frame_bytes,
    select_pair,
    struct_dict,
)


def stream(config, role, stop, publish):
    api = API(config.sdk_root)
    with ExitStack() as stack:
        context = api.own(stack, "ob_create_context", "ob_delete_context")
        listing = api.own(stack, "ob_query_device_list", "ob_delete_device_list", context)
        selected = select_device(devices(api, listing), config.data["cameras"][role])
        device = api.own(
            stack,
            "ob_device_list_get_device_by_uid",
            "ob_delete_device",
            listing,
            selected["uid"].encode(),
        )
        pipeline = api.own(stack, "ob_create_pipeline_with_device", "ob_delete_pipeline", device)
        color, ci, depth, di = select_pair(api, stack, pipeline)
        conf = api.own(stack, "ob_create_config", "ob_delete_config")
        api.call("ob_config_enable_stream", conf, color)
        api.call("ob_config_enable_stream", conf, depth)
        api.call("ob_config_set_align_mode", conf, 0)
        stack.callback(api.release, "ob_pipeline_stop", pipeline)
        api.call("ob_pipeline_start_with_config", pipeline, conf)
        params = struct_dict(api.call("ob_pipeline_get_camera_param", pipeline))
        if params["isMirrored"]:
            raise ValueError("当前设备报告镜像输出，不能混用已有内参")
        metadata = dict(
            role=role,
            rgb_serial=config.data["cameras"][role]["rgb_serial"],
            sdk_version=api.version,
            alignment="disabled_native_sensor_grids",
            color_input_profile=ci,
            depth_input_profile=di,
            parameters=params,
        )
        warmup = time.monotonic() + 0.8
        while not stop.is_set():
            with ExitStack() as frames:
                fs = api.call("ob_pipeline_wait_for_frameset", pipeline, 200)
                if not fs:
                    continue
                frames.callback(api.release, "ob_delete_frame", fs)
                cf = api.call("ob_frameset_color_frame", fs)
                df = api.call("ob_frameset_depth_frame", fs)
                for handle in (cf, df):
                    if handle:
                        frames.callback(api.release, "ob_delete_frame", handle)
                if not cf or not df or time.monotonic() < warmup:
                    continue
                raw = np.frombuffer(frame_bytes(api, cf), np.uint8)
                fmt = api.call("ob_frame_format", cf)
                h, w = api.call("ob_video_frame_height", cf), api.call("ob_video_frame_width", cf)
                if fmt == 5:
                    bgr = cv2.imdecode(raw, cv2.IMREAD_COLOR)
                elif fmt in (22, 23):
                    bgr = raw.reshape(h, w, 3).copy()
                    if fmt == 22:
                        bgr = cv2.cvtColor(bgr, cv2.COLOR_RGB2BGR)
                else:
                    raise ValueError("不支持的彩色格式")
                dh, dw = api.call("ob_video_frame_height", df), api.call("ob_video_frame_width", df)
                z = decode_depth(frame_bytes(api, df), api.call("ob_frame_format", df), dh, dw)
                stamp = time.monotonic()
                publish(
                    dict(
                        color=bgr,
                        depth=z,
                        scale_mm=api.call("ob_depth_frame_get_value_scale", df),
                        stamp=stamp,
                        metadata=metadata,
                        color_index=api.call("ob_frame_index", cf),
                        depth_index=api.call("ob_frame_index", df),
                        color_host_us=api.call("ob_frame_system_time_stamp_us", cf),
                        depth_host_us=api.call("ob_frame_system_time_stamp_us", df),
                    )
                )
