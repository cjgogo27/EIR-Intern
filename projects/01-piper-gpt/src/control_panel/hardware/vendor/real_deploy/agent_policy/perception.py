"""Task-independent RGB-D observation and agent-selected region measurement.

The agent identifies the object in images and supplies an interior pixel ROI.
A region is not semantic segmentation or a full-object bounding volume.
Existing RGBDCamera/hand-eye data are reused; no color or object-class rules.
"""

import hashlib
import json
import time
import uuid
from pathlib import Path


class RGBDObserver:
    def __init__(self, cameras, robot, geometry, T_base_top, T_link6_wrist, directory):
        self.cameras, self.robot, self.geometry = cameras, robot, geometry
        self.T_base_top, self.T_link6_wrist = T_base_top, T_link6_wrist
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.frames = {}

    def __call__(self):
        import cv2
        import numpy as np

        capture_id = uuid.uuid4().hex
        entries, frames = [], {}
        for role in ("wrist", "top"):
            before = self.robot.read_state(require_enabled=False)
            frame, arrival_stamp, seq = self.cameras[role].read_rgbd(
                max_age_s=1.0, require_new_since=self.cameras[role].seq(), timeout_s=2.0
            )
            after = self.robot.read_state(require_enabled=False)
            if max(abs(a - b) for a, b in zip(before.joints_rad, after.joints_rad)) > 0.01:
                raise RuntimeError("camera pose not stationary during observation")
            gap = frame.metadata.get("host_arrival_gap_ms")
            if gap is None or gap > 150:
                raise RuntimeError("RGB/depth arrival gap exceeds existing bound")
            transform = (
                np.asarray(self.T_base_top)
                if role == "top"
                else self.geometry.link6_transform(after.joints_rad) @ self.T_link6_wrist
            )
            paths = {}
            for kind, array in (("rgb", frame.color), ("depth", frame.depth)):
                path = self.directory / f"{capture_id}_{role}_{kind}.png"
                if not cv2.imwrite(str(path), array):
                    raise OSError("failed to save immutable RGB-D evidence")
                paths[kind] = str(path)
                entries.append(
                    {
                        "path": str(path),
                        "role": role,
                        "kind": kind,
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "host_arrival_time_s": arrival_stamp,
                        "camera_sequence": seq,
                    }
                )
            meta = self.directory / f"{capture_id}_{role}.json"
            meta.write_text(
                json.dumps(
                    {
                        "sdk_metadata": frame.metadata,
                        "scale_mm": frame.scale_mm,
                        "host_arrival_time_s": arrival_stamp,
                        "camera_sequence": seq,
                        "before_state": before.as_dict(),
                        "after_state": after.as_dict(),
                        "T_base_camera": transform.tolist(),
                        "hardware_synchronization_verified": False,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            entries.append(
                {
                    "path": str(meta),
                    "role": role,
                    "kind": "metadata",
                    "host_arrival_time_s": arrival_stamp,
                    "camera_sequence": seq,
                }
            )
            frames[role] = (frame, transform)
        self.frames[capture_id] = frames
        # Raw files persist. Keep bounded in-memory frames; old references keep
        # measured coordinates, never pretend to re-localize evicted frames.
        if len(self.frames) > 8:
            del self.frames[next(iter(self.frames))]
        return {
            "capture_id": capture_id,
            "media": entries,
            "returned_host_time_ns": time.time_ns(),
            "timestamp_basis": "per-camera SDK metadata + host arrivals + state brackets",
            "hardware_synchronization_verified": False,
        }

    def localize(self, observation, query, camera, region):
        import numpy as np

        frames = self.frames.get(observation["capture_id"])
        if frames is None:
            return {"status": "unavailable", "reason": "raw frame no longer resident"}
        if (
            not isinstance(region, list)
            or len(region) != 4
            or not all(type(v) is int for v in region)
        ):
            return {
                "status": "unavailable",
                "reason": "agent must supply interior pixel ROI [x0,y0,x1,y1]; no semantic model configured",
            }
        frame, transform = frames[camera]
        x0, y0, x1, y1 = region
        height, width = frame.depth.shape
        if not 0 <= x0 < x1 <= width or not 0 <= y0 < y1 <= height:
            raise ValueError("ROI outside aligned depth image")
        raw = frame.depth[y0:y1, x0:x1]
        valid = raw > 0
        if valid.sum() < 100 or valid.mean() < 0.5:
            return {
                "status": "unavailable",
                "reason": "insufficient depth; keep earlier same-run reference if valid",
            }
        ys, xs = np.where(valid)
        z = raw[valid].astype(float) * frame.scale_mm / 1000
        k = frame.metadata["sdk_post_d2c_camera_parameters"]["depthIntrinsic"]
        xyz = np.stack(
            [
                (xs + x0 - k["cx"]) * z / k["fx"],
                (ys + y0 - k["cy"]) * z / k["fy"],
                z,
                np.ones_like(z),
            ],
            axis=1,
        )
        world = (transform @ xyz.T).T[:, :3]
        center = np.median(world, axis=0)
        return {
            "status": "measured",
            "position_m": center.tolist(),
            "frame": "base_link",
            "position_definition": "median of visible surface in agent-selected region",
            "visible_extent_m": (
                np.percentile(world, 95, axis=0) - np.percentile(world, 5, axis=0)
            ).tolist(),
            "full_object_size_known": False,
            "semantic_identity_verified": False,
            "query": query,
            "region": region,
            "camera": camera,
            "valid_depth_pixels": int(valid.sum()),
            "valid_depth_ratio": float(valid.mean()),
            "uncertainty_model": "not calibrated; visible extent is NOT position uncertainty",
        }
