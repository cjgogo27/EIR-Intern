"""Calibration adapter over the same native RGB-D source used by experiments.

No rescaling, rectification, robot connection or calibration writes occur here.
"""
from __future__ import annotations

import copy
import hashlib
import queue
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_STATION = Path(__file__).resolve().parents[1] / '.local/stations/piper.yaml'


@dataclass
class CaptureConfig:
    path: Path
    data: dict

    @classmethod
    def load(cls, path):
        path = Path(path).expanduser().resolve()
        data = yaml.safe_load(path.read_text())
        if data.get('robot') != 'piper_standard' or not {'top', 'wrist'} <= data.get('cameras', {}).keys():
            raise ValueError('需要配置 top/wrist 的 Piper 工作站文件')
        return cls(path, data)

    @property
    def sdk_root(self):
        return (self.path.parent / self.data['orbbec_sdk']).resolve()

    def asset(self, key):
        ref = self.data['assets'][key]
        path = (self.path.parent / ref['path']).resolve()
        if hashlib.sha256(path.read_bytes()).hexdigest() != ref['sha256']:
            raise ValueError(f'{key} 文件与工作站记录的哈希不一致')
        return path

    def source(self, role):
        return 'orbbec-sdk://' + self.data['cameras'][role]['rgb_serial']

    def check_intrinsics_identity(self, role, intrinsics):
        data = intrinsics['data']
        serial = self.data['cameras'][role]['rgb_serial']
        profile = data.get('capture_profile')
        if profile:
            if profile['rgb_serial'] != serial or profile['backend'] != 'orbbec_sdk_v1':
                raise ValueError('内参与当前 SDK 相机身份不一致')
        elif serial not in data.get('source', ''):
            raise ValueError('旧内参中的设备身份与工作站相机不一致')
        # Legacy V4L2 intrinsics remain usable for checking, not certified as SDK calibration.
        return 'sdk_profile_recorded' if profile else 'legacy_rgb_model_requires_validation'


def publish(mailbox, item):
    try:
        mailbox.get_nowait()
    except queue.Empty:
        pass
    mailbox.put_nowait(item)


def metadata_for(frame, config, role, stamp):
    source = copy.deepcopy(frame.metadata)
    profile = {
        'backend': source['source'], 'sdk_version': source['sdk_version'],
        'role': role, 'rgb_serial': config.data['cameras'][role]['rgb_serial'],
        'image_size': list(frame.color.shape[1::-1]),
        'color_input_profile': source['color_input_profile'],
        'depth_input_profile': source['depth_input_profile'],
        'alignment': source['alignment'], 'color_transform': 'none',
        'color_channel_order': 'BGR',
    }
    return {'capture_profile': profile, 'frame': source,
            'device_binding': copy.deepcopy(config.data['cameras'][role]),
            'image_host_monotonic_s': stamp,
            'timestamp_kind': 'sdk_frame_published_host_monotonic',
            'hardware_exposure_synchronized': False}


def sdk_camera_worker(config, role, board, stop, mailbox, factory=None, detector=None):
    """Publish (raw BGR, corners, receive time, sequence, provenance)."""
    from enpire.env.forge.piper.camera import DabaiCamera
    from tools.camera_calibration.core import detect

    camera = None
    try:
        camera = (factory or DabaiCamera)(config.sdk_root, config.data['cameras'][role])
        previous = None
        sequence = 0
        while not stop.is_set():
            frame, stamp = camera.frame_with_timestamp()
            if stamp == previous:
                stop.wait(.01)
                continue
            previous = stamp
            image = frame.color.copy()
            metadata = metadata_for(frame, config, role, stamp)
            corners = (detector or detect)(image, board)
            if stop.is_set():
                break
            sequence += 1
            publish(mailbox, ('frame', (image, corners, stamp, sequence, metadata)))
            stop.wait(.025)
    except Exception as exc:
        publish(mailbox, ('error', str(exc)))
    finally:
        if camera:
            try:
                camera.close()
            except Exception as exc:
                publish(mailbox, ('error', 'SDK 相机释放失败：' + str(exc)))


def ensure_profile_match(samples, metadata):
    """Do not combine old unrecorded captures and new SDK captures in one group."""
    profile = metadata.get('capture_profile') if metadata else None
    for sample in samples:
        previous = (sample.get('capture_metadata') or {}).get('capture_profile')
        if previous != profile:
            raise ValueError('采集方式或相机配置已变化，请新建采集组，保留旧数据')


def check_frame_intrinsics(intrinsics, metadata):
    expected = intrinsics['data'].get('capture_profile')
    if expected and expected != (metadata or {}).get('capture_profile'):
        raise ValueError('当前 RGB 成像配置与内参记录不一致，请复核后重新采集')


def frame_metadata(live):
    return copy.deepcopy(live[4]) if len(live) > 4 else None
