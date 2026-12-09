"""Declared pose selection for Piper's grasp center; no scene-state access."""
import numpy as np
from scipy.spatial.transform import Rotation

RADIAL_TILTS_DEG = (0,-5,5,-10,10,-15,15,-20,20,-30,30,-45,45)


def move_grasp_center(arm, goal, reference_quat=None, on_step=None):
    """Move the grasp center along <=25 mm segments, selecting a feasible pose.

    This position-only primitive explicitly permits the recorded radial tilts.
    RobotArm.move remains an exact-pose request, with no orientation relaxation.
    """
    goal=np.asarray(goal,dtype=float)
    if goal.shape!=(3,) or not np.isfinite(goal).all():
        raise ValueError('grasp-center goal must contain three finite coordinates')
    env=arm.env
    if reference_quat is None:reference_quat=arm._reference_grasp_quat
    r0=Rotation.from_quat(np.asarray(reference_quat)[[1,2,3,0]])
    start_p,start_q=env.eef_pose_base()
    start_pad=start_p+Rotation.from_quat(start_q[[1,2,3,0]]).apply(arm.cfg.grasp_center_offset)
    count=max(1,int(np.ceil(np.linalg.norm(goal-start_pad)/.025)))
    arm.last_grasp_center_path=[]
    for step in range(1,count+1):
        pad=start_pad+(goal-start_pad)*(step/count)
        direction=pad.copy();direction[2]=0
        if np.linalg.norm(direction)<1e-8:return 'no_declared_pose_reachable'
        direction/=np.linalg.norm(direction);axis=np.cross([0,0,1],direction)
        selected=None
        for angle in RADIAL_TILTS_DEG:
            r=Rotation.from_rotvec(axis*np.deg2rad(angle))*r0
            q=r.as_quat()[[3,0,1,2]];tcp=pad-r.apply(arm.cfg.grasp_center_offset)
            sol,info=arm.ik.solve_accepted(tcp,q,env.joint_positions(),target_link_pos=tcp+r.apply(arm.cfg.tcp_offset))
            if sol is not None:selected=(angle,tcp,q);break
        if selected is None:return 'no_declared_pose_reachable'
        angle,tcp,q=selected
        result=arm.move(tcp,q)
        arm.last_grasp_center_path.append({'step':step,'pad':pad.tolist(),'radial_tilt_deg':angle,'tcp':tcp.tolist(),'quat':q.tolist(),'status':result})
        if on_step is not None:on_step(arm.last_grasp_center_path[-1])
        if result!='success':return result
    return 'success'
