"""Task-wide timed trajectory batches and explicitly labelled same-run references.

No controller, reset, verification or clearance implementation is replaced here.
Deadlines are serviced at confirmed batch boundaries, never by overlapping moves.
"""
from __future__ import annotations

from copy import deepcopy
import time
import numpy as np

WINDOW_CONFIG = {
    'replan_period_s': 1.0,
    'max_waypoints_per_batch': 4,
    'alignment_tolerance_mm': 10.0,
    'descent_goals_per_window': 3,
    'reference_max_age_s': 8.0,
    'reference_max_vertical_travel_mm': 20.0,
    'reference_max_lateral_travel_mm': 5.0,
    'phase_timeout_s': 120.0,
    'max_batches_per_phase': 160,
}


class TaskClock:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.last_observed = None

    def due(self):
        return (self.last_observed is None
                or self.clock() - self.last_observed >= WINDOW_CONFIG['replan_period_s'])

    def mark(self):
        now = self.clock()
        interval = None if self.last_observed is None else now - self.last_observed
        self.last_observed = now
        return interval


class SameTrialReference:
    """Owned by one runtime instance; never loads another round's coordinates."""
    def __init__(self):
        self.record = None
        self.acquired_at = None
        self.tip = None
        self.last_complete_top = None

    def observe(self, record, tip_mm, now):
        top = record.get('top_cube')
        live_wrist = (record.get('wrist_cube') is not None
                      and record.get('target_xyz_m') is not None
                      and record.get('target_source') not in ('none', 'short_memory', 'same_trial_reference'))
        if top is not None:
            if self.last_complete_top is not None and not live_wrist:
                shift = np.linalg.norm(np.subtract(top['xyz_m'], self.last_complete_top['xyz_m'])) * 1000
                uncertainty = (top.get('estimated_position_uncertainty_mm', 9.)
                               + self.last_complete_top.get('estimated_position_uncertainty_mm', 9.))
                if shift > max(10., uncertainty):
                    self.record = None
                    raise RuntimeError('当前顶部观测显示药盒移动，撤销已固定的本轮位置')
            self.last_complete_top = deepcopy(top)
        if not live_wrist:
            return False
        target = np.asarray(record['target_xyz_m'], float)
        tip = np.asarray(tip_mm, float)
        if target.shape != (3,) or tip.shape != (3,) or not np.isfinite(np.r_[target, tip, now]).all():
            raise ValueError('Invalid reference geometry')
        self.record = deepcopy(record)
        self.tip = tip.copy()
        self.acquired_at = float(now)
        return True

    def resolve(self, current_record, state, tip_mm, now):
        if self.record is None:
            raise RuntimeError('没有本轮已确认的腕部位置参考')
        age = float(now - self.acquired_at)
        delta = np.asarray(tip_mm, float) - self.tip
        if (not np.isfinite(np.r_[delta, age]).all() or not 0 <= age <= WINDOW_CONFIG['reference_max_age_s']
                or abs(delta[2]) > WINDOW_CONFIG['reference_max_vertical_travel_mm']
                or np.linalg.norm(delta[:2]) > WINDOW_CONFIG['reference_max_lateral_travel_mm']):
            raise RuntimeError('本轮位置参考超出时间或运动距离范围，需重新观测')
        result = deepcopy(current_record or self.record)
        point = deepcopy(self.record['wrist_cube'])
        point['estimated_position_uncertainty_mm'] = max(
            9.0, point.get('estimated_position_uncertainty_mm', 9.0)) + 1.0 + .1 * age
        point.update(position_source='same_trial_reference', is_current_measurement=False,
                     reference_observation_tag=self.record['tag'], reference_age_s=age)
        # Preserve current RGB/depth refs and raw detections. The point is explicitly
        # historical; separate reference refs make this distinction reconstructible.
        result.update(state=deepcopy(state), target_xyz_m=deepcopy(self.record['target_xyz_m']),
                      target_source='same_trial_reference', wrist_cube=point,
                      reference_basis={'tag': self.record['tag'], 'refs': self.record.get('refs'),
                          'age_s': age, 'tip_delta_mm': delta.tolist(),
                          'is_current_measurement': False,
                          'age_clock': 'host monotonic since accepted observation returned'})
        return result


def execute_timed_path(runtime, plan, *, execute, refresh, clock=time.monotonic):
    """Execute a list of checked targets; refresh at time boundaries, not each target.

    The existing executor still checks feedback at every joint target. This is
    not controller trajectory blending or a hard realtime scheduling promise.
    """
    started = clock()
    current = deepcopy(plan)
    remaining = list(current['waypoints_rad'])
    batches = []
    points_executed = 0
    total_length = 0.0
    while remaining:
        if clock() - started > WINDOW_CONFIG['phase_timeout_s'] or len(batches) >= WINDOW_CONFIG['max_batches_per_phase']:
            raise RuntimeError('任务轨迹窗口达到时间或批次数上限')
        if runtime._task_clock.due():
            refreshed = refresh(current)
            if refreshed is not None:
                current = refreshed
                remaining = list(current['waypoints_rad'])
                if not remaining:
                    break
        count = min(WINDOW_CONFIG['max_waypoints_per_batch'], len(remaining))
        chunk = deepcopy(current)
        chunk.update(stage=f"{plan['stage']}_window_{len(batches)+1:03d}",
                     parent_stage=plan['stage'], waypoints_rad=remaining[:count],
                     target_rad=remaining[count-1], task_window_managed=True)
        # Fresh state for every batch. It must still pass the existing idle/fault gate.
        state = runtime._planning_state()
        chunk['start_rad'] = state['joints_rad']
        runtime.decision('task_window_intent', source='runtime', stage=plan['stage'],
                         batch=len(batches)+1, waypoint_count=count,
                         replan_period_s=WINDOW_CONFIG['replan_period_s'])
        result = execute(chunk)  # Never retry an ambiguous or failed motion.
        batches.append(result)
        points_executed += count
        total_length += result.get('actual_ee_path_mm', 0.0)
        remaining = remaining[count:]
    if not batches:
        raise RuntimeError('任务轨迹窗口未产生可执行路径')
    report = {'ok': True, 'segment_count': points_executed,
              'actual_ee_path_mm': round(total_length, 3),
              'last_state': batches[-1]['last_state'], 'batch_count': len(batches),
              'controller_blending_verified': False}
    runtime.decision('task_window_phase_returned', source='runtime', stage=plan['stage'], **report)
    return report
