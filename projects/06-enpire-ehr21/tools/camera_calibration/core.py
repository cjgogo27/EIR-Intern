"""Offline chessboard calibration and auditable session storage."""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np


@dataclass(frozen=True)
class Board:
    columns: int = 9
    rows: int = 6
    square_mm: float = 19.5

    def __post_init__(self):
        if not (3 <= self.columns <= 30 and 3 <= self.rows <= 30):
            raise ValueError("内角点行列数须为 3～30。")
        if not math.isfinite(self.square_mm) or not 1 <= self.square_mm <= 200:
            raise ValueError("方格边长须为 1～200 mm。")

    @property
    def pattern(self):
        return self.columns, self.rows

    def object_points(self):
        points = np.zeros((self.columns * self.rows, 3), np.float32)
        points[:, :2] = np.mgrid[0 : self.columns, 0 : self.rows].T.reshape(-1, 2)
        points *= self.square_mm / 1000.0
        return points


def detect(image, board):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    found, corners = cv2.findChessboardCornersSB(
        gray, board.pattern, flags=cv2.CALIB_CB_NORMALIZE_IMAGE
    )
    return corners.astype(np.float32) if found else None


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )
    temporary.replace(path)


def pixel_rms(observed, predicted):
    delta = observed.reshape(-1, 2) - predicted.reshape(-1, 2)
    return float(np.sqrt(np.mean(np.sum(delta * delta, axis=1))))


class Session:
    def __init__(self, directory, role, board, source="offline"):
        if role not in ("top", "wrist"):
            raise ValueError("相机角色须为 top 或 wrist。")
        self.directory = Path(directory)
        self.role, self.board, self.source = role, board, source
        self.size = None
        self.samples = []
        self.result = None

    def save(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        atomic_json(
            self.directory / "session.json",
            {
                "schema_version": 1,
                "role": self.role,
                "board": asdict(self.board),
                "camera_mount": "eye_in_hand" if self.role == "wrist" else "eye_to_hand",
                "source": self.source,
                "image_size": self.size,
                "samples": self.samples,
            },
        )

    def invalidate(self):
        self.result = None
        result_path = self.directory / "intrinsics.json"
        if result_path.exists():
            result_path.rename(
                self.directory / f"intrinsics_superseded_{uuid.uuid4().hex[:8]}.json"
            )

    def add(self, image, corners, split="train", origin="import", capture_metadata=None):
        from tools.calibration_capture import ensure_profile_match
        ensure_profile_match(self.samples, capture_metadata)
        if split not in ("train", "validation"):
            raise ValueError("未知样本类型。")
        if corners is None:
            raise ValueError("未检测到完整棋盘，请确保 54 个内角点可见。")
        points = np.asarray(corners, dtype=np.float32).reshape(-1, 2)
        if len(points) != self.board.columns * self.board.rows or not np.isfinite(points).all():
            raise ValueError("角点数量或坐标无效。")
        size = (int(image.shape[1]), int(image.shape[0]))
        if self.size is not None and tuple(self.size) != size:
            raise ValueError(f"图像尺寸 {size} 与本组 {self.size} 不同，请新建采集组。")
        # Reject the same pose even when checkerboard indexing is reversed.
        for sample in self.samples:
            if not sample["enabled"]:
                continue
            old = np.asarray(sample["corners"], dtype=np.float32)
            if min(pixel_rms(old, points), pixel_rms(old, points[::-1])) < 3.0:
                raise ValueError("与已有照片几乎相同（角点变化 <3 px）；请改变位置、距离或倾角。")
        self.directory.mkdir(parents=True, exist_ok=True)
        (self.directory / "images").mkdir(exist_ok=True)
        name = f"{split}_{uuid.uuid4().hex[:12]}.png"
        relative = f"images/{name}"
        if not cv2.imwrite(str(self.directory / relative), image):
            raise ValueError("图像保存失败。")
        self.invalidate()
        self.size = size
        self.samples.append(
            {
                "file": relative,
                "split": split,
                "enabled": True,
                "corners": points.tolist(),
                "origin": origin,
                "capture_metadata": capture_metadata,
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "sharpness": float(
                    cv2.Laplacian(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
                ),
            }
        )
        self.save()

    def toggle(self, index):
        self.samples[index]["enabled"] = not self.samples[index]["enabled"]
        self.invalidate()
        self.save()

    @classmethod
    def load(cls, path):
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema_version") != 1:
            raise ValueError("不支持的采集组格式。")
        session = cls(path.parent, data["role"], Board(**data["board"]), data["source"])
        samples = data["samples"]
        size = tuple(data["image_size"]) if data["image_size"] else None
        for sample in samples:
            p = (path.parent / sample["file"]).resolve()
            if path.parent.resolve() not in p.parents:
                raise ValueError("采集组包含目录外图像。")
            im = cv2.imread(str(p))
            if im is None or (im.shape[1], im.shape[0]) != size:
                raise ValueError(f"图像缺失或尺寸不一致：{sample['file']}")
            corners = np.asarray(sample["corners"], dtype=np.float32)
            if (
                corners.shape != (session.board.columns * session.board.rows, 2)
                or not np.isfinite(corners).all()
            ):
                raise ValueError("保存的角点数据无效。")
            if sample["split"] not in ("train", "validation"):
                raise ValueError("保存的样本类型无效。")
        session.size, session.samples = size, samples
        # Recompute rather than trusting a possibly stale result file.
        return session

    def calibrate(self):
        training = [s for s in self.samples if s["enabled"] and s["split"] == "train"]
        validation = [s for s in self.samples if s["enabled"] and s["split"] == "validation"]
        if len(training) < 12:
            raise ValueError("至少需要 12 张有效求解照片，建议 25～30 张。验证照片不参与求解。")
        obj = self.board.object_points()
        image_points = [np.array(s["corners"], np.float32).reshape(-1, 1, 2) for s in training]
        rms, matrix, distortion, rotations, translations = cv2.calibrateCamera(
            [obj.copy() for _ in training], image_points, tuple(self.size), None, None
        )
        if (
            not all(np.isfinite(v).all() for v in (matrix, distortion, np.asarray(rms)))
            or min(matrix[0, 0], matrix[1, 1]) <= 0
        ):
            raise ValueError("求解产生无效内参，请补充不同角度的照片。")
        errors = []
        for sample, rotation, translation in zip(training, rotations, translations):
            projected, _ = cv2.projectPoints(obj, rotation, translation, matrix, distortion)
            errors.append(
                {
                    "file": sample["file"],
                    "split": "train",
                    "rms_px": pixel_rms(np.array(sample["corners"]), projected),
                }
            )
        validation_errors = []
        for sample in validation:
            observed = np.array(sample["corners"], np.float32).reshape(-1, 1, 2)
            ok, rotation, translation = cv2.solvePnP(obj, observed, matrix, distortion)
            if not ok:
                errors.append({"file": sample["file"], "split": "validation", "rms_px": None})
                continue
            projected, _ = cv2.projectPoints(obj, rotation, translation, matrix, distortion)
            error = pixel_rms(observed, projected)
            validation_errors.append(error)
            errors.append({"file": sample["file"], "split": "validation", "rms_px": error})
        warnings = []
        if len(training) < 25:
            warnings.append("求解照片不足 25 张，建议补充视角。")
        if len(validation) < 5:
            warnings.append("独立验证照片不足 5 张；建议另拍 5～10 张。")
        if len(validation_errors) != len(validation):
            warnings.append("部分独立验证照片的位姿求解失败。")
        if rms > 0.5:
            warnings.append("求解 RMS 高于 0.5 px，请检查逐张误差、板平整度和清晰度。")
        if validation_errors and max(validation_errors) > 1.0:
            warnings.append("独立验证最大 RMS 高于 1 px，请检查异常照片或补充覆盖。")
        w, h = self.size
        if not (0 < matrix[0, 2] < w and 0 < matrix[1, 2] < h):
            warnings.append("主点在图像范围外，标定可能退化。")
        all_corners = np.concatenate(image_points).reshape(-1, 2)
        extent = (all_corners.max(axis=0) - all_corners.min(axis=0)) / [w, h]
        if min(extent) < 0.65:
            warnings.append("角点覆盖范围较小，请补充画面边缘照片。")
        result = {
            "schema_version": 1,
            "calibration_type": "rgb_intrinsics_only",
            "capture_profile": (training[0].get("capture_metadata") or {}).get("capture_profile"),
            "camera_mount": "eye_in_hand" if self.role == "wrist" else "eye_to_hand",
            "extrinsics_calibrated": False,
            "role": self.role,
            "source": self.source,
            "board": asdict(self.board),
            "image_size": list(self.size),
            "K": matrix.tolist(),
            "D": distortion.ravel().tolist(),
            "distortion_model": "opencv_pinhole_k1_k2_p1_p2_k3",
            "object_point_unit": "meter",
            "rms_px": float(rms),
            "train_count": len(training),
            "validation_count": len(validation),
            "validation_rms_px": float(np.sqrt(np.mean(np.square(validation_errors))))
            if validation_errors
            else None,
            "validation_max_rms_px": max(validation_errors) if validation_errors else None,
            "per_image_errors": errors,
            "warnings": warnings,
            "opencv_version": cv2.__version__,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "notes": "内参结果，不包含手眼、TCP、深度对齐或抓取精度认证。验证时仅求棋盘位姿，未重新拟合内参。",
        }
        self.save()
        atomic_json(self.directory / "intrinsics.json", result)
        self.result = result
        return result
