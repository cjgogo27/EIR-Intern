"""Receive-only Linux SocketCAN; no transmit, enable, CAN setup or motion API."""
import collections
import socket
import struct
import threading
import time

import numpy as np
from scipy.spatial.transform import Rotation


def decode(frame):
    if len(frame) != 16:
        return None
    ident, length, payload = struct.unpack("=IB3x8s", frame)
    if ident not in (0x2A5, 0x2A6, 0x2A7) or length != 8:
        return None
    return ident, np.deg2rad(np.array(struct.unpack(">ii", payload), float) / 1000)


def forward(geometry, q):
    q = np.asarray(q, float)
    if q.shape != (6,) or not np.isfinite(q).all():
        raise ValueError("需要六个有限关节角（rad）")
    t = np.eye(4)
    # Thin full-pose adapter over the existing model's origins and axes.
    for origin, axis, angle in zip(geometry.origins, geometry.axes, q):
        r = np.eye(4)
        r[:3, :3] = Rotation.from_rotvec(axis * angle).as_matrix()
        t = t @ origin @ r
    return t


def stable_pose(history, stamp):
    window = [(t, q) for t, q in history if stamp - 1 <= t <= stamp + 0.4]
    if len(window) < 10 or window[0][0] > stamp - 0.9 or window[-1][0] < stamp + 0.3:
        raise ValueError("关节反馈不足或过期；请保持静止 2 秒后重新冻结")
    stamps, joints = zip(*window)
    if np.max(np.diff(stamps)) > 0.15:
        raise ValueError("关节反馈存在大于 150 ms 的缺口")
    spread = float(np.rad2deg(np.max(np.ptp(joints, axis=0))))
    if spread > 0.1:
        raise ValueError(f"机械臂未停稳（关节变化 {spread:.3f}°），请重新冻结")
    closest = min(window, key=lambda item: abs(item[0] - stamp))
    return closest[1], {"joint_max_span_deg": spread,
                        "image_joint_host_gap_ms": abs(closest[0] - stamp) * 1000,
                        "host_static_window_s": [stamps[0] - stamp, stamps[-1] - stamp],
                        "hardware_synchronized": False}


class Receiver:
    def __init__(self, interface):
        self.interface = interface
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.history = collections.deque(maxlen=3000)
        self.error = None
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self):
        try:
            with socket.socket(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as sock:
                sock.setsockopt(socket.SOL_CAN_RAW, socket.CAN_RAW_FILTER,
                                b"".join(struct.pack("=II", i, socket.CAN_EFF_FLAG | socket.CAN_RTR_FLAG | socket.CAN_SFF_MASK)
                                         for i in (0x2A5, 0x2A6, 0x2A7)))
                sock.settimeout(0.1)
                sock.bind((self.interface,))
                pieces = {}
                while not self.stop.is_set():
                    try:
                        result = decode(sock.recv(16))
                    except socket.timeout:
                        continue
                    if result is None:
                        continue
                    ident, angles = result
                    now = time.monotonic()
                    pieces[ident] = (now, angles)
                    if len(pieces) == 3:
                        values = [pieces[i] for i in (0x2A5, 0x2A6, 0x2A7)]
                        if max(t for t, _ in values) - min(t for t, _ in values) <= 0.03:
                            with self.lock:
                                self.history.append((now, np.concatenate([v for _, v in values])))
                        pieces.clear()
        except Exception as exc:
            self.error = str(exc)

    def snapshot(self):
        with self.lock:
            return list(self.history)

    def close(self):
        self.stop.set()
