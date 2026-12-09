"""Offline rendering, measurement and lossless snapshot storage."""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np


@dataclass
class Frame:
    color: np.ndarray  # BGR, unmodified SDK color
    depth: np.ndarray  # uint16 SDK D2C output; NOT the original depth-sensor grid
    scale_mm: float
    metadata: dict

    def validate(self):
        if self.color.dtype != np.uint8 or self.color.ndim != 3 or self.color.shape[2] != 3:
            raise ValueError("彩色图必须为 uint8 BGR")
        if self.depth.dtype != np.uint16 or self.depth.ndim != 2:
            raise ValueError("深度必须为二维 uint16")
        if self.color.shape[:2] != self.depth.shape or not self.depth.size:
            raise ValueError("D2C 输出必须与彩色图同尺寸，不能以缩放代替对齐")
        if not np.isfinite(self.scale_mm) or self.scale_mm <= 0:
            raise ValueError("无效的深度单位")
        if self.metadata.get("alignment") not in ("sdk_sw_d2c", "synthetic_d2c"):
            raise ValueError("缺少已对齐帧的来源标记")

    def meters(self):
        self.validate()
        depth = self.depth.astype(np.float32) * (self.scale_mm / 1000.0)
        depth[self.depth == 0] = np.nan
        return depth


def render(frame, near=0.2, far=2.0, alpha=0.45, edge_mm=30.0):
    """Display only; invalid depth is black and never fills measurement holes."""
    frame.validate()
    if not all(np.isfinite(v) for v in (near, far, alpha, edge_mm)):
        raise ValueError("显示参数必须为有限数值")
    if not 0 <= near < far or not 0 <= alpha <= 1 or edge_mm <= 0:
        raise ValueError("要求 0 ≤ 近端 < 远端，透明度 0～1，边缘阈值 > 0")
    z = frame.meters()
    valid = np.isfinite(z)
    levels = np.uint8(np.clip(np.nan_to_num((z - near) / (far - near)), 0, 1) * 255)
    depth_color = cv2.applyColorMap(255 - levels, cv2.COLORMAP_TURBO)
    depth_color[~valid] = 0
    overlay = frame.color.copy()
    blended = cv2.addWeighted(frame.color, 1 - alpha, depth_color, alpha, 0)
    overlay[valid] = blended[valid]
    edges = np.zeros(z.shape, bool)
    edges[:, 1:] |= valid[:, 1:] & valid[:, :-1] & (np.abs(np.diff(z, axis=1)) > edge_mm / 1000)
    edges[1:, :] |= valid[1:, :] & valid[:-1, :] & (np.abs(np.diff(z, axis=0)) > edge_mm / 1000)
    boundary = frame.color.copy()
    boundary[edges] = (0, 255, 0)
    return frame.color.copy(), depth_color, overlay, boundary


def measure(frame, x, y):
    z = frame.meters()
    h, w = z.shape
    if not (0 <= x < w and 0 <= y < h):
        raise ValueError("点击位置超出图像")
    patch = z[max(0, y - 2) : min(h, y + 3), max(0, x - 2) : min(w, x + 3)]
    valid = patch[np.isfinite(patch)]
    return {
        "pixel_xy": [int(x), int(y)],
        "center_z_m": float(z[y, x]) if np.isfinite(z[y, x]) else None,
        "neighbor_median_z_m": float(np.median(valid)) if valid.size else None,
        "neighbor_valid_count": int(valid.size),
        "neighbor_total_count": int(patch.size),
    }


def image_pixel(x, y, box, shape):
    """Invert letterboxed display coordinates; margins are not image pixels."""
    left, top, width, height = box
    if not (left <= x < left + width and top <= y < top + height):
        return None
    h, w = shape[:2]
    return min(w - 1, int((x - left) * w / width)), min(h - 1, int((y - top) * h / height))


def load_reference(path, role):
    raw = Path(path).read_bytes()
    data = json.loads(raw)
    if data.get("role") != role:
        raise ValueError("内参角色与当前 top/wrist 不一致")
    if data.get("image_size") != [640, 480]:
        raise ValueError("此工具当前要求原始彩色内参尺寸为 640×480")
    k = np.asarray(data.get("K"), dtype=float)
    d = np.asarray(data.get("D"), dtype=float)
    if k.shape != (3, 3) or d.shape != (5,) or not np.isfinite(k).all() or not np.isfinite(d).all():
        raise ValueError("内参 K/D 格式无效")
    if k[0, 0] <= 0 or k[1, 1] <= 0:
        raise ValueError("焦距必须为正")
    return {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "filename": Path(path).name,
        "data": data,
        "usage": "reference_only_not_applied_to_sdk_d2c",
    }


def save_snapshot(root, role, frame, reference=None, review=None, display=None):
    frame.validate()
    if role not in ("top", "wrist"):
        raise ValueError("无效相机角色")
    if frame.metadata.get("role", role) != role:
        raise ValueError("帧来源角色与保存角色不一致")
    if reference and reference["data"]["role"] != role:
        raise ValueError("参考内参角色不匹配")
    now = datetime.now(timezone.utc)
    directory = (
        Path(root).expanduser() / role / (now.strftime("%Y%m%dT%H%M%SZ_") + uuid.uuid4().hex[:8])
    )
    directory.mkdir(parents=True, exist_ok=False)
    display = display or {}
    views = render(frame, **display)
    for name, value in (
        ("color.png", frame.color),
        ("depth_d2c_u16.png", frame.depth),
        ("overlay.png", views[2]),
        ("depth_edges.png", views[3]),
    ):
        if not cv2.imwrite(str(directory / name), value):
            raise OSError(f"无法保存 {name}")
    np.save(directory / "depth_d2c_m.npy", frame.meters(), allow_pickle=False)
    data = {
        "schema_version": 1,
        "type": "depth_alignment_inspection",
        "role": role,
        "saved_at": now.isoformat(),
        "depth_scale_mm_per_unit": frame.scale_mm,
        "image_size": [frame.color.shape[1], frame.color.shape[0]],
        "frame": frame.metadata,
        "measured_rgb_intrinsics_reference": reference,
        "review": review or {"verdict": "未评估"},
        "display": display,
        "robot_extrinsics_calibrated": False,
        "tcp_calibrated": False,
        "notes": "SDK D2C 输出数值原样保存；不含原深度传感器网格。不构成精度认证。",
    }
    (directory / "metadata.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )
    return directory


def load_snapshot(directory):
    directory = Path(directory)
    metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
    if metadata.get("schema_version") != 1 or metadata.get("type") != "depth_alignment_inspection":
        raise ValueError("不是受支持的深度对齐记录")
    color = cv2.imread(str(directory / "color.png"), cv2.IMREAD_COLOR)
    depth = cv2.imread(str(directory / "depth_d2c_u16.png"), cv2.IMREAD_UNCHANGED)
    if color is None or depth is None:
        raise ValueError("缺少彩色或深度原始文件")
    frame = Frame(color, depth, float(metadata["depth_scale_mm_per_unit"]), metadata["frame"])
    frame.validate()
    if metadata.get("image_size") != [color.shape[1], color.shape[0]]:
        raise ValueError("记录的图像尺寸与文件不一致")
    if metadata.get("role") not in ("top", "wrist"):
        raise ValueError("记录缺少相机角色")
    return frame, metadata


def demo_frame(offset=0):
    """Synthetic plane and raised board; offset intentionally simulates bad D2C."""
    color = np.full((480, 640, 3), (65, 55, 45), np.uint8)
    color[130:340, 170:470] = 225
    for row in range(7):
        for col in range(10):
            if (row + col) % 2 == 0:
                color[130 + row * 30 : 160 + row * 30, 170 + col * 30 : 200 + col * 30] = 25
    depth = np.full((480, 640), 1000, np.uint16)
    depth[130:340, 170 + offset : 470 + offset] = 700
    depth[220:235, 310:330] = 0
    cv2.putText(
        color,
        "SIMULATION - NOT CAMERA DATA",
        (18, 38),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (70, 210, 255),
        2,
    )
    return Frame(
        color,
        depth,
        1.0,
        {
            "alignment": "synthetic_d2c",
            "source": "simulation",
            "offset_px": offset,
            "color_host_timestamp_us": 1000000,
            "depth_host_timestamp_us": 1002000,
            "host_arrival_gap_ms": 2.0,
            "hardware_sync_verified": False,
        },
    )
