"""Track the visible gripper finger in the top RGB view without metric calibration."""
from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from .percept import detect_red_basket


def find_finger_tip(top_bgr: np.ndarray) -> dict[str, Any] | None:
    """Return an image candidate while the finger overlaps the red basket.

    The basket defines a temporary image search window. This does not infer a
    calibrated TCP pixel, target depth, or a collision-free grasp path.
    """
    red = detect_red_basket(top_bgr)
    if len(red) != 1:
        return None
    height, width = top_bgr.shape[:2]
    bx, by, bw, bh = red[0].bbox
    left = max(0, bx + 15)
    right = min(width, bx + bw + 55)
    top = max(0, by + 25)
    bottom = min(height, by + bh - 20)
    if right - left < 50 or bottom - top < 25:
        return None
    hsv = cv2.cvtColor(top_bgr, cv2.COLOR_BGR2HSV)
    dark = ((hsv[:, :, 2] < 110) & (hsv[:, :, 1] < 120)).astype(np.uint8)
    mask = np.zeros((height, width), np.uint8)
    mask[top:bottom, left:right] = dark[top:bottom, left:right]
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    candidates = []
    for label in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[label])
        if x + w < right - 10 or w < 30 or area < 100:
            continue
        ys, _ = np.where((labels[:, x:min(x + 5, width)] == label))
        if not len(ys):
            continue
        candidates.append((area, x, int(np.median(ys)), [x, y, w, h]))
    if len(candidates) != 1:
        return None
    area, u, v, bbox = candidates[0]
    return {"u": u, "v": v, "area": area, "bbox": bbox,
            "red_bbox": [bx, by, bw, bh], "coordinate_frame": "top_camera_px",
            "limitation": "仅是夹爪末端图像候选；越出红筐附近时失效。"}
