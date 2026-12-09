"""Execute the final checked grasp approach from this trial's confirmed position."""
from copy import deepcopy
import time
import numpy as np


def committed_goals(tip, target, final_z, tolerance=10.):
    tip=np.asarray(tip,float); target=np.asarray(target,float)
    if not np.isfinite(np.r_[tip,target,final_z]).all():
        raise ValueError('Invalid committed grasp geometry')
    if np.linalg.norm(tip[:2]-target[:2])>tolerance or not final_z<=tip[2]<=target[2]+30:
        raise RuntimeError('本轮固定位置抓取尚未满足末段对中或高度条件')
    goals=[]
    z=float(tip[2])
    while z>final_z:
        z=max(float(final_z),z-2.)
        goals.append([float(tip[0]),float(tip[1]),z])
    return goals


def current_committed_basis(runtime):
    lock=runtime._committed_grasp_reference
    age=time.monotonic()-lock['started_at']
    if age>30:
        raise RuntimeError('固定位置末段执行超过30秒，停止闭爪')
    state=runtime._planning_state()
    tip=np.asarray(runtime.geometry.tcp_xyz_mm(state['joints_rad'],runtime.tip_offset_m))
    if np.linalg.norm(tip[:2]-lock['start_tip_mm'][:2])>5:
        raise RuntimeError('固定位置末段横向实测偏移超过5mm')
    basis=deepcopy(lock['basis']);basis['state']=state
    basis['target_source']='same_trial_committed_grasp_reference'
    basis['reference_basis'].update(is_current_measurement=False,
        committed_elapsed_s=age,phase='final_checked_descent',
        original_reference_range_applies_to='precommit observation phase')
    return basis


def execute_committed_descent(runtime,basis,box,rotation,offset):
    state=runtime._planning_state()
    tip=np.asarray(runtime.geometry.tcp_xyz_mm(state['joints_rad'],runtime.tip_offset_m))
    target=np.asarray(basis['target_xyz_m'])*1000+np.asarray(offset)
    fraction=getattr(runtime,'committed_grasp_height_fraction',None)
    depth=None if fraction is not None else float(getattr(runtime,'committed_grasp_depth_mm',18.))
    if depth is not None and not 18.<=depth<=24.:
        raise ValueError('Invalid committed grasp depth')
    from real_deploy.lib.grasp_height_profile import noncontact_grasp_height
    height_profile=noncontact_grasp_height(
        surface_z_mm=float(box['center_m'][2])*1000,
        table_z_mm=runtime.trial_data['local_table']['z_mm_p10_p50_p90'][1],
        finger_floor_z_mm=runtime.local_tip_floor_mm,
        opening_m=runtime.planning_gripper_opening_m,opening_axis_z=float(rotation[2,1]),
        preferred_depth_mm=depth,height_fraction=.45 if fraction is None else fraction)
    runtime.trial_data['grasp_height_profile']=height_profile
    final_z=height_profile['target_midpoint_z_mm']
    goals=committed_goals(tip,target,final_z)
    if not goals:
        return basis
    locked=deepcopy(basis);locked['state']=state
    locked['reference_basis']=deepcopy(basis.get('reference_basis',{}))
    locked['target_source']='same_trial_committed_grasp_reference'
    for source in ('top_cube','wrist_cube'):
        if locked.get(source):
            locked[source]['is_current_measurement']=False
            locked[source]['position_source']='same_trial_committed_grasp_reference'
    runtime._committed_grasp_reference={'basis':locked,'started_at':time.monotonic(),
        'start_tip_mm':tip.tolist(),'final_z_mm':final_z}
    plan=runtime._pose_sequence_plan('B_committed_final_descent',goals,rotation)
    runtime._check_descent_gap(plan,locked,box)
    runtime.decision('committed_final_descent_intent',source='runtime',
        basis=locked,planned_goals_mm=goals,reason='本轮已确认位置；接近遮挡不要求重新定位；整条轨迹仍通过原间隙检查')
    runtime.trial_data['committed_final_descent']={'basis':locked,'goals_mm':goals,
        'motion_status':'requested_outcome_pending'}
    runtime._save_data()
    runtime._move(plan)
    final=current_committed_basis(runtime)
    actual=np.asarray(runtime.geometry.tcp_xyz_mm(final['state']['joints_rad'],runtime.tip_offset_m))
    corrections=[]
    for index in range(2):
        residual=float(actual[2]-final_z)
        if abs(residual)<=.8:
            break
        if not .8<residual<=2.:
            break
        correction=runtime._pose_sequence_plan(f'B_committed_height_correction_{index+1}',
            [[*lock_xy(runtime),final_z]],rotation)
        runtime._check_descent_gap(correction,final,box)
        corrections.append({'before_tip_mm':actual.tolist(),'residual_mm':residual,
                            'motion_status':'requested_outcome_pending'})
        runtime.trial_data['committed_final_descent']['height_corrections']=corrections
        runtime._save_data()
        runtime._move(correction)
        corrections[-1]['motion_status']='returned'
        final=current_committed_basis(runtime)
        actual=np.asarray(runtime.geometry.tcp_xyz_mm(final['state']['joints_rad'],runtime.tip_offset_m))
    runtime.trial_data['committed_final_descent'].update(final_tip_mm=actual.tolist(),
        final_z_error_mm=float(actual[2]-final_z))
    runtime._save_data()
    if abs(actual[2]-final_z)>.8:
        raise RuntimeError('固定位置下降修正后仍未到预定闭爪高度')
    runtime._check_descent_gap({'stage':'B_committed_final_gap',
        'start_rad':final['state']['joints_rad'],'waypoints_rad':[final['state']['joints_rad']]},final,box)
    runtime.trial_data['committed_final_descent'].update(motion_status='returned',
        final_tip_mm=actual.tolist(),final_basis=final)
    runtime._save_data()
    return final


def lock_xy(runtime):
    return runtime._committed_grasp_reference['start_tip_mm'][:2]
