"""Piper IO semantics only; collection action targets and policy stay unchanged."""
import math,time,numpy as np
from scipy.spatial.transform import Rotation
from real_deploy.lib.safety import SafetyGuard,SafetyError

class PhysicalRotationGuard(SafetyGuard):
    def __init__(self,cfg=None,*,workspace_blocking=True):
        super().__init__(cfg);self.workspace_blocking=workspace_blocking
    def check_ee_workspace(self,xyz_mm,cfg):
        xyz=np.asarray(xyz_mm,float)
        if xyz.shape!=(3,) or not np.isfinite(xyz).all():raise SafetyError('末端工作空间目标无效')
        if self.workspace_blocking:return super().check_ee_workspace(xyz_mm,cfg)
    @staticmethod
    def check_ee_rot_step(current,target,cfg):
        values=np.asarray([current,target],float)
        if values.shape!=(2,3) or not np.isfinite(values).all():raise SafetyError('姿态反馈或目标无效')
        rotations=Rotation.from_euler('xyz',values,degrees=True)
        angle=float(np.rad2deg((rotations[0].inv()*rotations[1]).magnitude()))
        if angle>cfg.max_ee_rot_step_deg+1e-9:raise SafetyError(f'末端实际空间转角 {angle:.2f}° 超过上限 {cfg.max_ee_rot_step_deg}°')
        return angle

def normalize_near_zero_path(geometry,path,goal):
    """ENPIRE checked_home_path's zero-band planning, with stricter pose bounds.

    Normalize only if every sample remains within collector IK acceptance
    (1mm/0.5deg), then revalidate the WHOLE resulting path using normal guards.
    This does not reset joints, change zero offsets, or reinterpret busy as idle.
    No recovery command is sent on timeout.
    """
    output=[];changed=0;deviations=[]
    for original in path:
        q=np.asarray(original,float);candidate=np.where(abs(q)<math.radians(.5),0.,q)
        geometry.check_joints(candidate)
        old=geometry.tcp_pose(q);new=geometry.tcp_pose(candidate)
        pe=float(np.linalg.norm(old[:3,3]-new[:3,3]));re=float(Rotation.from_matrix(old[:3,:3].T@new[:3,:3]).magnitude())
        if pe>.001 or re>math.radians(.5):candidate=q.copy();pe=re=0.
        changed+=int(np.count_nonzero(candidate!=q));deviations.append((pe,re));output.append(candidate.tolist())
    if output:
        final=geometry.tcp_pose(output[-1])
        if np.linalg.norm(final[:3,3]-goal[:3,3])>.001 or Rotation.from_matrix(final[:3,:3].T@goal[:3,:3]).magnitude()>math.radians(.5):
            output=[list(q) for q in path];changed=0;deviations=[]
    return output,{'source':'ENPIRE real_deploy/lib/home_return_geometry.py checked_home_path zero-band principle; applied to collection poses with 1mm/0.5deg bounds','zero_band_deg':.5,'modified_joint_values':changed,'maximum_tcp_deviation_mm':max([d[0]*1000 for d in deviations],default=0),'maximum_rotation_deviation_deg':max([math.degrees(d[1]) for d in deviations],default=0),'arrival_tolerance_changed':False,'whole_path_recheck_required':True}

class TrajectoryDivergence(ValueError):
    """实测偏离计划超过预算：由 execute_stream 触发重同步，而不是熔断整轮。"""
    divergence=True


def execute_checked_path(driver,path,scene,obstacles):
    """Use the already bundled bounded Piper streamer, with final REAL idle.

    Intermediate IK samples are trajectory points, not separate MOVE-J tasks.
    All targets and the polyline are unchanged; no spatial blending, resets,
    measured-position recovery, or relaxed terminal flag is introduced here.
    """
    from real_deploy.lib.continuous_joint_path import execute_stream
    from motion_batches import plan_timed_batches
    from geometry import continuous_rpy
    driver.robot.last_motion_sent=False
    before=driver.state();opening=driver.opening()
    # Prepare EVERY batch before any command. Planning failures can therefore
    # safely return to the original collector's observation/recovery loop.
    trajectories=plan_timed_batches(before['joints_rad'],path)
    def monitor(state,target):
        # Show-Harness 每帧只做三件事：检查点、偏离判定、关节限位+指尖地板。
        # 不做 FK/控制器比对（两者来自不同 CAN 帧，运动中必然不一致），
        # 不做笛卡尔单步限幅（SH 没有），不做点云碰撞（SH 没有）。
        driver.checkpoint()
        if driver.camera.video:driver.camera.video.check()
        goal=driver.geometry.fk.link6_transform(target)
        if np.linalg.norm(goal[:3,3]*1000-state.ee_xyz_mm)>7:raise TrajectoryDivergence('实时轨迹跟踪位置误差超过7mm')
        driver.check_geometry_path(state.joints_rad,[target],obstacles,opening)
    driver.record({'type':'bounded_stream_plan','duration_s':sum(t['duration_s'] for t in trajectories),'batches':len(trajectories),'batch_durations_s':[t['duration_s'] for t in trajectories],'samples':sum(len(t['positions']) for t in trajectories),'spatial_blending':False,'terminal_idle_required':True,'source':'unchanged bundled continuous_joint_path.py; partition only at checked path vertices'})
    result=None
    for index,trajectory in enumerate(trajectories,1):
        driver.checkpoint()
        driver.event('motion_batch',{'batch':index,'batches':len(trajectories),'duration_s':trajectory['duration_s'],'message':f"执行第 {index}/{len(trajectories)} 批轨迹，预计 {trajectory['duration_s']:.1f} 秒；等待真实到位反馈。"})
        try:
            result=execute_stream(driver.robot,trajectory,monitor)
        finally:
            if driver.robot.last_motion_sent:
                driver.physical_execution=True
                driver.arm_motion_batches+=1
        driver.record({'type':'motion_batch_completed','batch':index,'batches':len(trajectories),'terminal_idle_confirmed':result['terminal_idle_confirmed']})
    return result

def supported_stationary_hold(robot,geometry,cal,record,stopped=lambda:False):
    """Only the explicitly supported UI preparation can clear a stale busy goal.

    Require fresh continuously stationary healthy feedback, hold its measured
    pose once, and require actual idle. Never enable, reset, or accept busy as
    arrival. Never called from an API action or automatic task startup.
    """
    samples=[];started=time.monotonic()
    while time.monotonic()-started<1.3:
        if stopped():raise RuntimeError('用户已停止设备准备，请保持支撑')
        s=robot.read_state(require_enabled=True,wait_s=.2)
        if s.ctrl_mode!=1 or s.arm_status or s.err_code or s.motion_status not in (0,1) or time.time()-s.timestamp>.15:raise RuntimeError('恢复到位前状态无效')
        samples.append(s);time.sleep(.05)
    reference=samples[-1];q=np.asarray(reference.joints_rad)
    if len(samples)<20 or samples[-1].timestamp-samples[0].timestamp<1:raise RuntimeError('未取得足够连续反馈')
    if np.max(np.ptp([v.joints_rad for v in samples],axis=0))>.0003 or np.max(np.ptp([v.ee_xyz_mm for v in samples],axis=0))>.5:raise RuntimeError('机械臂尚未持续静止，禁止保持目标恢复')
    geometry.check_joints(q);geometry.check_path(q,[],np.eye(4),uncertainty_m=cal['table_uncertainty_m'],margin_m=.005,opening_m=float(np.clip(reference.gripper_m,0,.1)),table_plane_base=cal['table_plane_base']);robot.guard.gate_joint_move(q,q)
    if stopped():raise RuntimeError('用户已停止设备准备，请保持支撑')
    if reference.motion_status==1:
        from real_deploy.lib.safety import JOINT_RAD_TO_SDK
        robot._sdk.MotionCtrl_2(1,1,2,0);robot._sdk.JointCtrl(*[round(v*JOINT_RAD_TO_SDK) for v in q]);record('explicit_stationary_hold',{'target_is_measured_pose':True,'target_rad':q.tolist()})
    deadline=time.monotonic()+3;idle=[]
    while time.monotonic()<deadline:
        if stopped():raise RuntimeError('用户已停止设备准备，请保持支撑')
        s=robot.read_state(require_enabled=True,wait_s=.2)
        if s.ctrl_mode!=1 or s.arm_status or s.err_code or time.time()-s.timestamp>.15 or np.max(abs(np.asarray(s.joints_rad)-q))>.003:raise RuntimeError('保持恢复时反馈异常，请保持支撑')
        if s.motion_status==0:
            if not idle or s.timestamp>idle[-1].timestamp:idle.append(s)
            if len(idle)>=5 and idle[-1].timestamp-idle[0].timestamp>=.3:record('stationary_hold_idle_confirmed',s.as_dict());return s
        else:idle=[]
        time.sleep(.05)
    raise RuntimeError('控制器仍未报告真实到位；保持停止，不开始任务')
