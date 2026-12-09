"""Hardware-free page lifecycle; explicit read-only probe and optional preview."""
import contextlib, pathlib, json, os, sys, time, hashlib, subprocess, threading
from types import SimpleNamespace

class RuntimeAdapter:

    def __init__(self, deployment):
        self.path = pathlib.Path(deployment)
        self.preview = CameraPreview(self)

    def deployment(self):
        return json.loads(self.path.read_text(encoding='utf8'))

    def stop(self):
        d = self.deployment()
        base = d.get('preparation_root')
        if base:
            (pathlib.Path(base) / 'REAL_EXECUTION_PAUSED').write_text(json.dumps({'reason': 'User clicked Stop in Guava panel', 'at_unix': time.time()}))

    def probe(self):
        """One explicit read-only device check; no SDK init/enable/reset."""
        d = self.deployment()
        base = d.get('preparation_root')
        python = d.get('hardware_probe_python')
        if not base or not python:
            return {'connected': False, 'message': '尚未配置真机服务器。', 'hardware_commands_sent': False}
        try:
            result = subprocess.run([python, '-B', str(pathlib.Path(__file__).parent / 'connection_probe.py'), str(self.path)], capture_output=True, text=True, timeout=8)
            if result.returncode:
                return {'connected': False, 'message': '只读检查进程失败，请查看服务器日志。', 'hardware_commands_sent': False}
            value = json.loads(result.stdout.splitlines()[-1])
            return value
        except (subprocess.TimeoutExpired, OSError, ValueError):
            return {'connected': False, 'message': '设备检查超时或不可用。', 'hardware_commands_sent': False}

class CameraPreview:

    def __init__(self, adapter):
        self.adapter = adapter
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = None
        self.frames = {}
        self.state = 'off'
        self.error = None

    def status(self):
        with self.lock:
            return {'state': self.state, 'error': self.error, 'roles': {k: {'timestamp': v[1], 'age_s': round(time.time() - v[1], 2)} for k, v in self.frames.items()}}

    def frame(self, role):
        with self.lock:
            value = self.frames.get(role)
            return value[0] if value and time.time() - value[1] < 2 else None

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            self.stop_event.clear()
            self.state = 'opening'
            self.error = None
            self.frames = {}
            self.thread = threading.Thread(target=self._worker, daemon=True)
            self.thread.start()

    def close(self, wait=False):
        self.stop_event.set()
        if wait and self.thread:
            self.thread.join(timeout=12)

    def _worker(self):
        cameras = {}
        leases = []
        try:
            d = self.adapter.deployment()
            cfg = json.loads(pathlib.Path(d['config_path']).read_text())
            sys.path.insert(0, cfg['preparation_root'])
            os.environ['ORBBEC_SDK_ROOT'] = cfg['sdk_library']
            import fcntl
            for name in [cfg['can_lock_path'], str(pathlib.Path(cfg['preparation_root']) / 'runs/camera_exclusive.lock')]:
                lease = open(name, 'a+')
                leases.append(lease)
                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            from guava_real.camera.orbbec_camera import RGBDCamera
            import cv2
            for role in ['top', 'wrist']:
                if self.stop_event.is_set():
                    return
                camera = RGBDCamera(role, cfg[role + '_camera_uid_prefix'])
                cameras[role] = camera
                camera.open(timeout_s=12)
            self.state = 'on'
            while not self.stop_event.is_set():
                for role, camera in cameras.items():
                    frame, stamp, seq = camera.read_rgbd(timeout_s=2)
                    ok, buffer = cv2.imencode('.jpg', frame.color, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                    if ok:
                        with self.lock:
                            self.frames[role] = (buffer.tobytes(), stamp)
                self.stop_event.wait(0.2)
        except BlockingIOError:
            self.error = '另一版本的任务、设备准备或预览正在使用本站设备，请先关闭它。'
        except Exception:
            self.error = '相机不可用，请检查 USB 供电和连接。'
        finally:
            for camera in cameras.values():
                camera.close()
            for lease in reversed(leases):
                lease.close()
            with self.lock:
                self.state = 'off'
                self.frames = {}
