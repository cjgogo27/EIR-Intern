"""Partition a checked path for ENPIRE's unchanged 90-second streamer.

Only split at existing path vertices. Never shortcut geometry, increase speed,
or send commands while planning. All batches are prepared before dispatch.
"""
import numpy as np
from real_deploy.lib.continuous_joint_path import timed_polyline


class MotionPlanRejected(ValueError):
    """A pure pre-dispatch planning rejection, not a controller fault."""


def plan_timed_batches(start, waypoints):
    try:
        points = np.asarray([start] + list(waypoints), dtype=float)
    except (ValueError, TypeError) as exc:
        raise MotionPlanRejected('Invalid joint polyline') from exc
    if points.ndim != 2 or points.shape[1] != 6 or len(points) < 2 or not np.isfinite(points).all():
        raise MotionPlanRejected('Invalid joint polyline')

    def partition(first, rest):
        try:
            return [timed_polyline(first, rest)]
        except ValueError as exc:
            if str(exc) != 'Continuous batch exceeds 90 seconds':
                raise MotionPlanRejected(str(exc)) from exc
            if len(rest) == 1:
                raise MotionPlanRejected('A single checked segment exceeds the stream duration; no motion dispatched') from exc
            middle = len(rest) // 2
            return partition(first, rest[:middle]) + partition(rest[middle - 1], rest[middle:])

    return partition(points[0].tolist(), points[1:].tolist())
