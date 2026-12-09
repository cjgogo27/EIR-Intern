"""Stateful web adapter for the existing hand-eye solver; no robot commands."""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np

from tools.calibration_capture import CaptureConfig, check_frame_intrinsics, metadata_for
from tools.camera_calibration.core import Board, atomic_json

from .core import (
    MAX_RESIDUAL_DEG,
    MAX_RESIDUAL_MM,
    ResidualError,
    board_pose,
    digest,
    load_intrinsics,
    load_reused_wrist,
    locate_board_with_known_wrist,
    solve_top,
    solve_wrist,
)


def now():
    return datetime.now(timezone.utc).isoformat()


class LiveCapture:
    """Own raw RGB and receive-only CAN, preserving image/pose timestamps."""
    def __init__(self, config, role):
        self.config, self.role = config, role
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.latest = None
        self.error = None
        self.unreleased = None
        self.receiver = None
        self.thread = threading.Thread(target=self.run, daemon=True)
        if role == 'wrist':
            from .feedback import Receiver
            self.receiver = Receiver(config.data['can_interface'])
            self.receiver.thread.start()
        self.thread.start()

    def run(self):
        from enpire.env.forge.piper.camera import DabaiCamera
        camera = None
        try:
            camera = DabaiCamera(self.config.sdk_root, self.config.data['cameras'][self.role])
            previous = None
            while not self.stop_event.is_set():
                frame, stamp = camera.frame_with_timestamp()
                if stamp != previous:
                    previous = stamp
                    item = (frame.color.copy(), stamp, metadata_for(frame, self.config, self.role, stamp))
                    with self.lock:
                        self.latest = item
                self.stop_event.wait(.04)
        except Exception as exc:
            self.error = str(exc)
            self.unreleased = getattr(exc, 'camera', None)
        finally:
            if camera is not None:
                try:
                    camera.close()
                except Exception as exc:
                    self.unreleased = camera
                    self.error = '相机释放失败：' + str(exc)

    def frame(self):
        with self.lock:
            if self.error:
                raise ValueError(self.error)
            if self.latest is None or time.monotonic() - self.latest[1] > 1:
                raise ValueError('等待新图像；若持续无图，请关闭其他相机程序后重新连接')
            return self.latest

    def close(self):
        self.stop_event.set()
        if self.receiver:
            self.receiver.close()
            self.receiver.thread.join(timeout=1)
        self.thread.join(timeout=16)
        if self.thread.is_alive():
            raise RuntimeError('相机仍在释放，请再次点击断开')
        if self.unreleased is not None:
            self.unreleased.close()
            self.unreleased = None


class WebSession:
    def __init__(self, station, output, *, capture_factory=LiveCapture):
        self.station_path = Path(station).resolve()
        self.output = Path(output).resolve()
        self.output.mkdir(parents=True, exist_ok=True)
        self.capture_factory = capture_factory
        self.lock = threading.RLock()
        self.revision = 0
        self.data = None
        self.directory = None
        self.live = None
        self.frozen = None

    def check_revision(self, revision):
        if revision != self.revision:
            raise ValueError('标定状态已变化，请刷新后重试')

    def config(self):
        cfg = CaptureConfig.load(self.station_path)
        if self.data:
            for key, expected in self.data['station_assets'].items():
                if digest(cfg.asset(key)) != expected:
                    raise ValueError('工作站标定或模型已改变，请新建标定会话')
        return cfg

    def editable(self):
        if self.data is None:
            raise ValueError('请先新建或恢复标定会话')
        if self.data.get('activation'):
            raise ValueError('该结果已应用，请新建会话以保留已生效标定')
        self.config()

    def persist(self):
        atomic_json(self.directory / 'session.json', self.data)

    def new(self, mode='full', confirmed=False):
        if self.live:
            raise ValueError('请先断开相机')
        if not confirmed:
            raise ValueError('请确认棋盘固定、模型正确，并在整个流程中保持棋盘不动')
        cfg = CaptureConfig.load(self.station_path)
        intr = {r: load_intrinsics(cfg.asset(r + '_intrinsics'), r) for r in ('wrist', 'top')}
        for role in intr:
            cfg.check_intrinsics_identity(role, intr[role])
        reused = load_reused_wrist(cfg.asset('extrinsics'), intr['wrist'], digest(cfg.asset('urdf'))) if mode == 'reuse' else None
        name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ_') + uuid4().hex[:8]
        self.directory = self.output / name
        (self.directory / 'images').mkdir(parents=True)
        self.data = {'schema_version': 1, 'workflow': 'fixed_board_reused_wrist_top' if reused else 'fixed_board_wrist_assisted_top',
                     'reused_wrist': reused, 'wrist_mount_unchanged_operator_confirmed': bool(reused),
                     'board': asdict(Board()), 'translation_unit': 'm', 'base_frame': 'base_link', 'reference_frame': 'link6',
                     'urdf_path': str(cfg.asset('urdf')), 'urdf_sha256': digest(cfg.asset('urdf')),
                     'intrinsics': intr, 'station_assets': {k: digest(cfg.asset(k)) for k in cfg.data['assets']},
                     'samples': [], 'results': {}, 'board_unmoved_operator_confirmed': True,
                     'independent_accuracy_verified': False, 'applied_to_robot': False, 'created_at': now()}
        self.frozen = None
        self.persist()

    def sessions(self):
        rows = []
        for p in sorted(self.output.glob('*/session.json'), reverse=True):
            if p.is_symlink() or p.parent.is_symlink():
                continue
            try:
                d = json.loads(p.read_text())
                rows.append({'id': p.parent.name, 'created_at': d.get('created_at'),
                             'samples': len(d['samples']), 'applied': (p.parent / 'activation.json').is_file()})
            except (OSError, ValueError, KeyError):
                continue
        return rows

    def restore(self, ident):
        if self.live:
            raise ValueError('请先断开相机')
        if ident not in {s['id'] for s in self.sessions()}:
            raise ValueError('标定会话不存在')
        directory = self.output / ident
        data = json.loads((directory / 'session.json').read_text())
        receipt = directory / 'activation.json'
        if receipt.is_file():
            data['activation'] = json.loads(receipt.read_text())
        cfg = CaptureConfig.load(self.station_path)
        if not data.get('activation'):
            for k, sha in data['station_assets'].items():
                if digest(cfg.asset(k)) != sha:
                    raise ValueError('此会话的工作站资料已变化，请新建会话')
        self.data, self.directory, self.frozen = data, directory, None

    def connect(self, role, confirmed):
        self.editable()
        if not confirmed:
            raise ValueError('请确认棋盘仍在原位')
        if self.live:
            raise ValueError('请先断开当前相机再切换')
        if role == 'top' and 'wrist' not in self.data['results']:
            raise ValueError('请先完成 wrist 求解，再采集 top')
        self.live = self.capture_factory(self.config(), role)
        self.frozen = None

    def disconnect(self):
        if self.live:
            self.live.close()
            self.live = None
        self.frozen = None

    def freeze(self):
        from enpire.env.forge.piper.kinematics import PiperKinematics
        from tools.camera_calibration.core import detect

        from .feedback import stable_pose
        self.editable()
        if not self.live:
            raise ValueError('请先连接相机')
        image, stamp, metadata = self.live.frame()
        if time.monotonic() - stamp > .5:
            raise ValueError('图像过期，请重新冻结')
        role = self.live.role
        check_frame_intrinsics(self.data['intrinsics'][role], metadata)
        corners = detect(image, Board())
        if corners is None:
            raise ValueError('未识别全部 54 个角点，请调整视角、光照并完整露出棋盘')
        frozen = {'id': uuid4().hex, 'role': role, 'image': image.copy(),
                  'corners': corners.reshape(-1, 2), 'stamp': stamp, 'metadata': metadata,
                  'origin_selected': False, 'captured_at': now()}
        if role == 'wrist':
            time.sleep(max(0, stamp + .45 - time.monotonic()))
            receiver = self.live.receiver
            if receiver is None or receiver.error:
                raise ValueError('CAN 只读反馈不可用：' + str(getattr(receiver, 'error', '无反馈')))
            q, timing = stable_pose(receiver.snapshot(), stamp)
            frozen.update(joints_rad=q.tolist(), timing=timing,
                          T_base_link6=PiperKinematics(self.data['urdf_path'], np.eye(4)).link6(q).tolist())
        self.frozen = frozen

    def origin(self, frozen_id, x, y):
        f = self.frozen
        if not f or frozen_id != f['id']:
            raise ValueError('冻结画面已变化，请重新选择原点')
        distance = np.linalg.norm(f['corners'] - [x, y], axis=1)
        index = int(np.argmin(distance))
        if distance[index] > 20 or index not in (0, 53):
            raise ValueError('请选择实体红色标记旁的端点内角点（0 或 53）')
        if index == 53:
            f['corners'] = f['corners'][::-1].copy()
        f['origin_selected'] = True

    def invalidate(self, role):
        self.data['results'].pop('top', None)
        if role == 'wrist':
            self.data['results'].pop('wrist', None)
        path = self.directory / 'extrinsics.json'
        if path.exists():
            path.rename(self.directory / ('extrinsics_superseded_' + uuid4().hex[:8] + '.json'))

    def save(self, frozen_id, confirmed):
        import cv2
        self.editable()
        f = self.frozen
        if not f or f['id'] != frozen_id or not f['origin_selected'] or not confirmed:
            raise ValueError('请先选择原点并确认原点、X/Y 方向与实体一致，棋盘未移动')
        if f['role'] == 'wrist':
            for s in self.data['samples']:
                if s['role'] == 'wrist' and s['enabled'] and np.max(np.abs(np.array(s['joints_rad']) - f['joints_rad'])) < np.deg2rad(2):
                    raise ValueError('与已有腕部姿态太接近，请换姿态后采集')
        pose, rms = board_pose(f['image'], f['corners'], self.data['intrinsics'][f['role']])
        ident = uuid4().hex[:12]
        image_path = f"images/{f['role']}_{ident}.png"
        if not cv2.imwrite(str(self.directory / image_path), f['image']):
            raise ValueError('原图保存失败')
        sample = {'id': ident, 'role': f['role'], 'enabled': True, 'image': image_path,
                  'corners': f['corners'].tolist(), 'T_camera_board': pose.tolist(), 'pnp_rms_px': rms,
                  'origin_operator_confirmed': True, 'source': self.config().source(f['role']),
                  'captured_at': f['captured_at'], 'image_host_monotonic_s': f['stamp'], 'capture_metadata': f['metadata']}
        if f['role'] == 'wrist':
            sample.update({k: f[k] for k in ('joints_rad', 'timing', 'T_base_link6')})
        self.invalidate(f['role'])
        self.data['samples'].append(sample)
        self.persist()
        self.frozen = None

    def toggle(self, ident):
        self.editable()
        sample = next((s for s in self.data['samples'] if s['id'] == ident), None)
        if sample is None:
            raise ValueError('样本不存在')
        sample['enabled'] = not sample['enabled']
        self.invalidate(sample['role'])
        self.persist()

    def solve(self, role, confirmed):
        self.editable()
        if not confirmed:
            raise ValueError('请确认整个采集期间棋盘未移动')
        samples = [s for s in self.data['samples'] if s['role'] == role and s['enabled']]
        try:
            if role == 'wrist':
                result = locate_board_with_known_wrist(samples, self.data['reused_wrist']) if self.data['reused_wrist'] else solve_wrist(samples)
            else:
                if 'wrist' not in self.data['results']:
                    raise ValueError('请先求解 wrist')
                result = solve_top(samples, self.data['results']['wrist'])
        except ResidualError as exc:
            numbers = {s['id']: i for i, s in enumerate(self.data['samples'], 1)}
            lines = [str(exc),
                     f'超限样本（编号与样本列表一致；门限：位置 {MAX_RESIDUAL_MM} mm / 角度 {MAX_RESIDUAL_DEG}°）：']
            for sample, mm, deg in zip(samples, exc.fit['per_sample_mm'], exc.fit['per_sample_deg'], strict=True):
                if mm > MAX_RESIDUAL_MM or deg > MAX_RESIDUAL_DEG:
                    position_flag = '【超限】' if mm > MAX_RESIDUAL_MM else ''
                    angle_flag = '【超限】' if deg > MAX_RESIDUAL_DEG else ''
                    lines.append(f"第 {numbers[sample['id']]} 条（{role.upper()}）："
                                 f'位置 {mm:.3f} mm{position_flag}；角度 {deg:.3f}°{angle_flag}')
            lines.append('以上为相对本次联合求解结果的残差。请在样本列表回看，排除需重采的样本后重新采集、求解。')
            raise ValueError('\n'.join(lines)) from exc
        self.invalidate(role)
        self.data['results'][role] = result
        self.persist()
        if role == 'top':
            atomic_json(self.directory / 'extrinsics.json', self.export())

    def export(self):
        d = self.data
        return {'schema_version': 1, 'workflow': d['workflow'], 'reused_wrist': d['reused_wrist'],
                'wrist_mount_unchanged_operator_confirmed': d['wrist_mount_unchanged_operator_confirmed'],
                'translation_unit': 'm', 'transform_direction': 'p_A = T_A_B @ p_B', 'base_frame': 'base_link',
                'reference_frame': 'link6', 'camera_frame': 'RGB optical', 'T_world_base': np.eye(4).tolist(),
                'T_link6_wrist': d['results']['wrist']['T_link6_wrist'], 'T_base_board': d['results']['wrist']['T_base_board'],
                'T_base_top': d['results']['top']['T_base_top'], 'diagnostics': d['results'],
                'session': 'session.json', 'session_sha256': digest(self.directory / 'session.json'),
                'independent_accuracy_verified': False, 'applied_to_robot': False}

    def apply(self, confirmed):
        import yaml

        from enpire.env.forge.piper.station import PiperStation
        self.editable()
        if self.live:
            raise ValueError('请先断开标定相机，再应用结果')
        if not confirmed or 'top' not in self.data['results']:
            raise ValueError('请先完成两台相机求解并确认应用新外参')
        original = self.station_path.read_bytes()
        config = yaml.safe_load(original)
        source = self.directory / 'extrinsics.json'
        # Regenerate export from the current, persisted samples/results only.
        atomic_json(source, self.export())
        newconfig = copy.deepcopy(config)
        newconfig['assets']['extrinsics'] = {'path': os.path.relpath(source, self.station_path.parent), 'sha256': digest(source)}
        candidate = self.station_path.with_name('.handeye-' + uuid4().hex + '.yaml')
        candidate.write_text(yaml.safe_dump(newconfig, sort_keys=False, allow_unicode=True))
        try:
            PiperStation.load(candidate)
            self.config()
            if self.station_path.read_bytes() != original:
                raise ValueError('工作站被其他程序修改，请重新检查')
            (self.directory / 'station_before.yaml').write_bytes(original)
            # Do not mutate session.json after hashing it into the exported calibration.
            activation = {'applied_at': now(), 'station': str(self.station_path),
                          'extrinsics': str(source), 'sha256': digest(source), 'previous': config['assets']['extrinsics']}
            candidate.replace(self.station_path)
        finally:
            candidate.unlink(missing_ok=True)
        atomic_json(self.directory / 'activation.json', activation)
        self.data['activation'] = activation  # Runtime-only; restore reads the separate receipt.

    def image(self, ident=None):
        import cv2
        if ident:
            sample = next((s for s in (self.data or {}).get('samples', []) if s['id'] == ident), None)
            if not sample:
                raise ValueError('样本不存在')
            path = (self.directory / sample['image']).resolve()
            if not path.is_relative_to(self.directory.resolve()) or path.is_symlink():
                raise ValueError('无效图像路径')
            image = cv2.imread(str(path))
            if image is None:
                raise ValueError('原图无法读取')
        elif self.frozen:
            image = self.frozen['image']
        elif self.live:
            image = self.live.frame()[0]
        else:
            raise ValueError('相机未连接')
        ok, data = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if not ok:
            raise ValueError('图像编码失败')
        return data.tobytes()

    def state(self):
        d = self.data or {}
        f = self.frozen
        receiver = self.live.receiver if self.live else None
        history = receiver.snapshot() if receiver else []
        fresh = bool(history and time.monotonic() - history[-1][0] < .3)
        return {'revision': self.revision, 'session_id': self.directory.name if self.directory else None,
                'directory': str(self.directory) if self.directory else None, 'sessions': self.sessions(),
                'mode': 'reuse' if d.get('reused_wrist') else 'full', 'connected': self.live is not None,
                'role': self.live.role if self.live else None, 'error': (self.live.error or (receiver.error if receiver else None)) if self.live else None,
                'joints_deg': np.rad2deg(history[-1][1]).tolist() if fresh else None,
                'feedback_fresh': fresh, 'results': d.get('results', {}), 'activation': d.get('activation'),
                'samples': [{k: s[k] for k in ('id', 'role', 'enabled', 'corners', 'pnp_rms_px', 'captured_at')} for s in d.get('samples', [])],
                'frozen': None if f is None else {'id': f['id'], 'role': f['role'], 'corners': f['corners'].tolist(), 'origin_selected': f['origin_selected']},
                'assets': d.get('station_assets', {}), 'independent_accuracy_verified': False}
