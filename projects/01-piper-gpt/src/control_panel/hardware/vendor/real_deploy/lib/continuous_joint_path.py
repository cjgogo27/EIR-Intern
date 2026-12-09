"""Opt-in bounded streaming of already checked joint polylines.

No spatial blending: straight runs use quintic time scaling. Direction changes
and batch endpoints have zero commanded velocity. Intermediate collinear points
do not require idle. Controller version and terminal idle remain explicit.
"""
import math
import time
import numpy as np
from real_deploy.lib.piper_io import RobotError
from real_deploy.lib.safety import JOINT_RAD_TO_SDK

PERIOD=.02
MAX_VELOCITY=.05
MAX_ACCELERATION=.10

def timed_polyline(start, waypoints):
    pts=np.asarray([start]+list(waypoints),float)
    if pts.ndim!=2 or pts.shape[1]!=6 or len(pts)<2 or not np.isfinite(pts).all():
        raise ValueError('Invalid joint polyline')
    pts=pts[np.r_[True,np.max(abs(np.diff(pts,axis=0)),axis=1)>1e-10]]
    if len(pts)<2:
        return {'positions':[list(start)],'times':[0.], 'straight_runs':0,'duration_s':0.}
    runs=[];begin=0
    for i in range(1,len(pts)-1):
        a=pts[i]-pts[begin];b=pts[i+1]-pts[i]
        collinear=np.dot(a,b)>0 and np.linalg.norm(b-a*np.dot(a,b)/np.dot(a,a))<1e-9
        if not collinear:runs.append((pts[begin],pts[i]));begin=i
    runs.append((pts[begin],pts[-1]))
    positions=[pts[0].tolist()];times=[0.];elapsed=0.
    for a,b in runs:
        distance=float(np.max(abs(b-a)))
        duration=max(.2,1.875*distance/MAX_VELOCITY,math.sqrt(5.774*distance/MAX_ACCELERATION))
        count=math.ceil(duration/PERIOD);duration=count*PERIOD
        for k in range(1,count+1):
            u=k/count;s=10*u**3-15*u**4+6*u**5
            positions.append((a+(b-a)*s).tolist());times.append(elapsed+k*PERIOD)
        elapsed+=duration
    if elapsed>90:raise ValueError('Continuous batch exceeds 90 seconds')
    return {'positions':positions,'times':times,'straight_runs':len(runs),'duration_s':elapsed,
            'period_s':PERIOD,'max_velocity_rad_s':MAX_VELOCITY,
            'max_acceleration_rad_s2':MAX_ACCELERATION,'spatial_blending':False}

def execute_stream(robot, trajectory, check_feedback):
    """Stream a checked joint path at 50 Hz; resync instead of aborting on lag.

    Phase 1 policy (Show-Harness style):
      * tracking deviation <= divergence_resync_deg  -> tolerated, no abort;
      * deviation >  threshold  -> re-plan from the MEASURED pose to the same
        final target and continue (never accumulate error into a stale plan);
      * terminal arrival: 0.01 rad stable, 5 samples spanning >=0.1 s, 3 s window.
    """
    robot.last_motion_sent=False
    if robot.motion_inhibited_reason:raise RobotError(robot.motion_inhibited_reason)
    before=robot.read_state(require_enabled=True)
    if robot._sdk.GetPiperFirmwareVersion()!='S-V1.8-2':
        raise RobotError('Continuous mode requires verified S-V1.8-2 firmware')
    rejected_state=None
    def healthy(s):
        nonlocal rejected_state
        if (not s.enabled or s.ctrl_mode!=1 or s.arm_status!=0 or s.err_code!=0
                or s.motion_status not in (0,1) or not 0<=time.time()-s.timestamp<.15):
            rejected_state=s.as_dict()
            raise RobotError('Continuous execution received invalid or stale feedback')
    healthy(before)
    if before.motion_status!=0:
        # 上一段刚结束、机构仍在收尾时会短暂报告 motion_status=1。
        # 给它一个有界窗口进入静止，而不是立刻失败。
        deadline=time.monotonic()+3.
        while time.monotonic()<deadline:
            time.sleep(PERIOD)
            try:before=robot.read_state(require_enabled=True,wait_s=.2)
            except Exception as exc:raise RobotError('Cannot re-read state while waiting for idle: '+str(exc))
            healthy(before)
            if before.motion_status==0:break
        if before.motion_status!=0:raise RobotError('Continuous batch must start from confirmed idle')
    target=list(trajectory['positions'][-1])
    _raw=getattr(robot,'cfg',None)
    cfg=_raw if isinstance(_raw,dict) else (getattr(robot,'station_cfg',None) or {})
    divergence_rad=math.radians(float(cfg.get('divergence_resync_deg',8.0)))
    max_resyncs=int(cfg.get('divergence_max_resyncs',3))
    samples=[];commands=[];resyncs=[];sent=False;arrival_timeout=False
    started=time.monotonic();current=list(before.joints_rad);last=before
    # 发送前把每条指令夹进关节限位（Show-Harness 的 clamp-every-iterate）：
    # 容忍"实测贴在限位上"，但绝不把越界值发给控制器（那会触发 arm_status=1 报警）。
    _g=getattr(robot,'guard',None);_sc=getattr(_g,'cfg',None)
    _lo=list(getattr(_sc,'joint_min_rad',None) or []);_hi=list(getattr(_sc,'joint_max_rad',None) or [])
    clip=(lambda v:[min(max(float(a),l),h) for a,l,h in zip(v,_lo,_hi)]) if len(_lo)==6 and len(_hi)==6 else (lambda v:[float(a) for a in v])
    try:
        while True:
            plan=timed_polyline(current,[target])
            qs=plan['positions'];ts=plan['times']
            for a,b in zip(qs,qs[1:]):robot.guard.gate_joint_move(a,b)
            check_feedback(before,qs[0])
            # 单步限幅比较的是"上一条指令 -> 本条指令"，不是"实测 -> 指令"。
            # 实测与指令之差是跟踪误差，由 divergence_resync 单独处理。
            robot._sdk.MotionCtrl_2(0x01,0x01,5,0x00)   # 每段一次，不逐帧重发
            prev=list(clip(current))
            diverged=None;t0=time.monotonic()
            for q,due in zip(qs,ts):
                wait=t0+due-time.monotonic()
                if wait>0:time.sleep(wait)
                lag=time.monotonic()-t0-due
                if lag>.08:raise RobotError('Continuous sender missed its timing deadline')
                state=robot.read_state(require_enabled=True,wait_s=.1);healthy(state)
                deviation=max(abs(a-b) for a,b in zip(state.joints_rad,q))
                if deviation>divergence_rad:
                    diverged=(list(state.joints_rad),deviation);last=state;break
                try:check_feedback(state,q)
                except Exception as exc:
                    if getattr(exc,'divergence',False):
                        diverged=(list(state.joints_rad),deviation);last=state;break
                    raise
                q=clip(q)
                robot.guard.gate_joint_move(prev,q);prev=list(q)
                raw=[round(v*JOINT_RAD_TO_SDK) for v in q]
                if time.monotonic()-t0-due>.08:
                    raise RobotError('Continuous feedback check exceeded command deadline')
                robot._sdk.JointCtrl(*raw);sent=True;robot.last_motion_sent=True
                commands.append({'host_timestamp':time.time(),'elapsed_s':time.monotonic()-started,
                                 'target_rad':q,'scheduler_lag_s':lag})
                samples.append(state.as_dict());last=state
            if diverged is None:break
            resyncs.append({'at_s':round(time.monotonic()-t0,3),'deviation_deg':round(math.degrees(diverged[1]),2),
                            'measured_rad':diverged[0]})
            robot._log({'event':'continuous_divergence_resync','time':time.time(),
                        'deviation_deg':round(math.degrees(diverged[1]),2),'count':len(resyncs),
                        'threshold_deg':round(math.degrees(divergence_rad),2)})
            if len(resyncs)>max_resyncs:
                raise RobotError('Continuous divergence persisted after %d resyncs (last %.2f deg)'
                                 %(max_resyncs,math.degrees(diverged[1])))
            current=diverged[0]
        robot._sdk.MotionCtrl_2(0x01,0x01,5,0x00)
        robot._sdk.JointCtrl(*[round(v*JOINT_RAD_TO_SDK) for v in clip(target)])
        deadline=time.monotonic()+3.;stable=[]
        while time.monotonic()<deadline:
            time.sleep(PERIOD)
            state=robot.read_state(require_enabled=True,wait_s=.1);healthy(state)
            check_feedback(state,target);sample=state.as_dict();samples.append(sample);last=state
            if max(abs(a-b) for a,b in zip(state.joints_rad,target))<=.01:
                if not stable or state.timestamp>stable[-1]['timestamp']:stable.append(sample)
                if len(stable)>=5 and stable[-1]['timestamp']-stable[0]['timestamp']>=.1:
                    break
            else:stable=[]
        else:
            arrival_timeout=True
            raise RobotError('Continuous batch terminal arrival timed out')
        result={'ok':True,'command_sent':True,'before':before.as_dict(),'after':last.as_dict(),
                'samples':samples,'command_samples':commands,'resyncs':resyncs,
                'elapsed_s':time.monotonic()-started,
                'execution_mode':'bounded_position_speed_stream','terminal_idle_confirmed':True}
        robot._log({'event':'continuous_joint_path','time':time.time(),**result})
        return result
    except Exception as exc:
        settled_nonarrival=bool(arrival_timeout and robot._settled_nonarrival(samples,target,.01,time.time()))
        robot.motion_inhibited_reason='Continuous execution interrupted; fresh recovery assessment required'
        stop_error=None
        if settled_nonarrival:
            robot._stationary_timeout_context={'target_rad':target,'tolerance_rad':.01}
        else:
            try:robot._sdk.MotionCtrl_1(0x01,0x00,0x00)
            except Exception as stop:stop_error=str(stop)
        robot._log({'event':'continuous_joint_path_failed','time':time.time(),'command_sent':sent,
                    'samples':samples,'command_samples':commands,'resyncs':resyncs,'error':str(exc),
                    'stop_error':stop_error,'rejected_state':rejected_state,
                    'settled_nonarrival':settled_nonarrival,
                    'emergency_stop_sent':not settled_nonarrival and stop_error is None})
        raise
