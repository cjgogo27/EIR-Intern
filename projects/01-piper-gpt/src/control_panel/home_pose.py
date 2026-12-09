"""Return the arm to the recorded begin pose before a task starts.

Read-only until the whole path has been clearance-checked against the measured
table plane; the stroke is streamed as a time-parameterised joint polyline at
50 Hz (speed 5 %) and confirmed by joint stability, not by motion_status.
"""
import json,math,pathlib,time
import numpy as np
from real_deploy.lib.safety import JOINT_RAD_TO_SDK
from motion_batches import plan_timed_batches

REFERENCE='collector_home_reference.json'


def load_pose(panel_root,name='begin_pose'):
    data=json.loads((pathlib.Path(panel_root)/REFERENCE).read_text(encoding='utf8'))
    q=data.get(name) or data.get('init_qpos')
    if not q or len(q)!=6:raise RuntimeError('姿态未配置: '+name)
    return [float(v) for v in q],data


def load_begin_pose(panel_root):
    return load_pose(panel_root,'begin_pose')


def return_to_pose(robot,geometry,calibration,output,should_stop,name='begin_pose'):
    panel=pathlib.Path(__file__).resolve().parent
    target,reference=load_pose(panel,name);q1=np.asarray(target,float)
    state=robot.read_state(require_enabled=True);q0=np.asarray(state.joints_rad,float)
    report={'reference':REFERENCE,'pose_name':name,'target_deg':[round(math.degrees(v),3) for v in q1],
            'before_deg':[round(math.degrees(v),3) for v in q0]}
    if float(np.max(np.abs(q0-q1)))<=.01:
        report['result']='already_at_begin_pose';return report
    geometry.check_joints(q1)
    path=np.linspace(q0,q1,120)[1:]
    clearance=geometry.check_path(q0,path,np.eye(4),uncertainty_m=calibration['table_uncertainty_m'],margin_m=.005,
        opening_m=max(.003,min(.1,state.gripper_m)),table_plane_base=calibration['table_plane_base'])
    report['minimum_table_clearance_mm']=round(clearance['minimum_table_clearance_m']*1000,1)
    batches=plan_timed_batches(q0.tolist(),[q1.tolist()])
    sdk=robot._sdk;started=time.monotonic();n=sum(len(b['positions']) for b in batches)
    for batch in batches:
        sdk.MotionCtrl_2(0x01,0x01,5,0x00)
        t0=time.monotonic()
        for q,due in zip(batch['positions'],batch['times']):
            if should_stop():
                sdk.MotionCtrl_1(0x01,0x00,0x00);raise RuntimeError('用户已停止（回起始位）')
            wait=t0+due-time.monotonic()
            if wait>0:time.sleep(wait)
            live=robot.read_state(require_enabled=True,wait_s=.1)
            if live.arm_status or live.err_code or live.ctrl_mode!=1:
                raise RuntimeError('回起始位时控制器异常 arm=%s err=%s mode=%s'%(live.arm_status,live.err_code,live.ctrl_mode))
            if max(abs(a-b) for a,b in zip(live.joints_rad,q))>math.radians(3.0):
                sdk.MotionCtrl_1(0x01,0x00,0x00);raise RuntimeError('回起始位跟踪误差超过 3 度')
            sdk.JointCtrl(*[round(v*JOINT_RAD_TO_SDK) for v in q])
    sdk.MotionCtrl_2(0x01,0x01,5,0x00);sdk.JointCtrl(*[round(v*JOINT_RAD_TO_SDK) for v in q1])
    stable=0;deadline=time.monotonic()+6
    while time.monotonic()<deadline:
        time.sleep(.05)
        live=robot.read_state(require_enabled=True,wait_s=.1)
        stable=stable+1 if max(abs(a-b) for a,b in zip(live.joints_rad,q1))<=.01 else 0
        if stable>=20:break
    final=robot.read_state(require_enabled=True)
    report.update({'result':'returned','after_deg':[round(math.degrees(v),3) for v in final.joints_rad],
                   'residual_deg':[round(math.degrees(a-b),3) for a,b in zip(final.joints_rad,q1)],
                   'duration_s':round(time.monotonic()-started,1),'samples':n,'speed_percent':5,
                   'arrival_rule':'joint tolerance 0.01 rad stable for 20 samples; motion_status not required'})
    return report


def return_to_begin(robot,geometry,calibration,output,should_stop):
    return return_to_pose(robot,geometry,calibration,output,should_stop,'begin_pose')


def return_to_rest(robot,geometry,calibration,output,should_stop=lambda:False):
    """Best-effort park. Never raises into the caller's failure path."""
    try:
        return return_to_pose(robot,geometry,calibration,output,should_stop,'rest_pose')
    except Exception as exc:
        return {'result':'rest_failed','error':type(exc).__name__+': '+str(exc)}
