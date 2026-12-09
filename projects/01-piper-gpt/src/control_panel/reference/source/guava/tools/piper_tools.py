"""Piper tools using calibrated RGB-D and the validated grasp-center path.

Only image/depth/calibration, measured joints/TCP/aperture and declared
installation geometry enter these skills. Simulator object IDs are not used.
"""
import json
import functools
import numpy as np
from scipy.spatial.transform import Rotation
from guava.robot.piper_motion import move_grasp_center
from guava.tools.tools import (_refresh,_unproject_pointclouds,
    _remove_statistical_outliers,_grasp_feedback,_move_feedback,_branch_grasp_target)


def _pad(ctx):
    p,q=ctx.env.eef_pose_base()
    return p+Rotation.from_quat(q[[1,2,3,0]]).apply(ctx.arm.cfg.grasp_center_offset)


def _path(ctx,goal,quat=None):
    status=move_grasp_center(ctx.arm,goal,reference_quat=quat)
    if status!='success':
        raise RuntimeError('grasp-center motion failed: '+status)
    return status


def _save_view(ctx):
    _refresh(ctx)
    return tuple(x.copy() for x in (ctx.last_rgb,ctx.last_depth,ctx.last_K,ctx.last_pose_mat))


def home_pose(ctx):
    """With an empty open gripper, move to the observation pose and acquire two views.

    This is a physical movement. It raises the grasp center before moving aside.
    Use initially or when the arm obscures the scene. It does not release an object.
    """
    if ctx.arm.gripper_width()<.06:
        return json.dumps({'home':'refused','reason':'Open an empty gripper before moving to the observation pose.'})
    ctx._piper_estimates={}
    goal=_pad(ctx);goal[2]=max(goal[2],.145);_path(ctx,goal)
    _path(ctx,[.20,0,.145]);first=_save_view(ctx)
    _path(ctx,[.20,.15,.20]);second=_save_view(ctx)
    ctx._piper_scan_views=[first,second]
    return json.dumps({'home':'success','observation_views':2,'motion':'recorded radial tilt selection','grasp_center_offset_local_m':list(ctx.arm.cfg.grasp_center_offset)})


def _estimate(ctx,target):
    # A scan is an explicitly requested observation action. Estimates from it
    # describe the stationary scene until a contact-capable action invalidates it.
    cache=getattr(ctx,'_piper_estimates',{})
    if target in cache:return cache[target]
    views=getattr(ctx,'_piper_scan_views',None) or [_save_view(ctx)]
    clouds=[]
    tabletop=-float(ctx.model_z_offset)
    for rgb,depth,K,T in views:
        mask=ctx.perception.get_mask(target,rgb)
        _,pc=_unproject_pointclouds(depth,K,mask)
        pc=_remove_statistical_outliers(pc,k=20,std_ratio=2)
        points=(T@np.c_[pc,np.ones(len(pc))].T).T[:,:3]
        points=points[np.isfinite(points).all(1)&(points[:,2]>tabletop+.002)]
        if len(points)>=10:clouds.append(points)
    if not clouds:raise RuntimeError('No valid visible depth for '+target+'; clear the view and observe again.')
    points=np.concatenate(clouds);lo,hi=np.quantile(points,[.005,.995],axis=0)
    result={'center':(lo+hi)/2,'low':lo,'high':hi,'points':points,'views':len(clouds)}
    cache[target]=result;ctx._piper_estimates=cache
    return result


def get_position(ctx,object_name:str)->list[float]:
    """Return the RGB-D visible-bounds center [x,y,z] in robot base frame.

    This is a visual estimate, not a known object origin. home_pose obtains
    complementary views when the arm hides the target.
    """
    return _estimate(ctx,object_name)['center'].tolist()


def get_position_and_size(ctx,object_name:str)->str:
    """Return RGB-D center and visible extents in robot base frame."""
    m=_estimate(ctx,object_name)
    return json.dumps({'center':m['center'].tolist(),'extents':(m['high']-m['low']).tolist(),'views':m['views'],'source':'RGB-D visible bounds; stationary-scene estimate'})


def _invalidate(ctx):
    ctx._piper_estimates={};ctx._piper_scan_views=[]


def move(ctx,target_position:list[float])->str:
    """Move the retained 65.5 mm TCP to [x,y,z] in robot base frame, preserving orientation.

    Uses <=25 mm segments. A failed segment stops the move and is reported.
    """
    goal=np.asarray(target_position,dtype=float)
    if goal.shape!=(3,) or not np.isfinite(goal).all():raise ValueError('Invalid position')
    _invalidate(ctx)
    start,q=ctx.env.eef_pose_base();n=max(1,int(np.ceil(np.linalg.norm(goal-start)/.025)))
    completed = 0
    for i in range(1,n+1):
        result=ctx.arm.move(start+(goal-start)*i/n,q)
        if result!='success':break
        completed += 1
    out = json.loads(_move_feedback(ctx,result))
    actual, _ = ctx.env.eef_pose_base()
    endpoint_error = float(np.linalg.norm(np.asarray(actual)-goal))
    segment_error = out.pop('error_m', None)
    if segment_error is not None:
        out['last_segment_error_m'] = segment_error
    out['error_m'] = round(max(endpoint_error, segment_error or 0.) if result=='success' else endpoint_error, 5)
    out['completed_segments'] = completed
    out['planned_segments'] = n
    out['landed'] = bool(out.get('landed') and result=='success' and endpoint_error<=.005)
    if result=='success':
        out['execution'] = 'completed'
    elif completed:
        out['execution'] = 'partial'
        out['warning'] = 'Earlier segments executed; the full target was not reached. Use the current observed pose before planning the next action.'
    elif result.startswith(('ik_rejected:', 'invalid_')):
        out['execution'] = 'not_started'
    else:
        out['execution'] = 'attempted'
    return json.dumps(out)


def grasp(ctx,target:str)->str:
    """Use observed target geometry to approach, descend and close the Piper gripper.

    Requires prior unobscured observation. Closure is unconfirmed; lift and
    inspect the intended object afterward. The skill targets the pad center,
    converting it to the retained TCP with the explicit local tool offset.
    """
    m=_estimate(ctx,target)
    reference=np.asarray(ctx.arm._reference_grasp_quat)
    ext=m['high']-m['low']
    # Circular/compact footprints keep the validated reference yaw. Elongated
    # footprints align the physical local-Y closing axis with the minor PCA axis.
    if min(ext[:2])/max(max(ext[:2]),1e-6)<.75:
        xy=m['points'][:,:2];_,_,vt=np.linalg.svd(xy-xy.mean(0),full_matrices=False)
        minor=vt[1];r=Rotation.from_quat(reference[[1,2,3,0]]);jaw=r.as_matrix()[:2,1]
        delta=np.arctan2(minor[1],minor[0])-np.arctan2(jaw[1],jaw[0]);delta=(delta+np.pi/2)%np.pi-np.pi/2
        reference=(Rotation.from_rotvec([0,0,delta])*r).as_quat()[[3,0,1,2]]
    goal,perturbed=_branch_grasp_target(ctx,m['center']+[0,0,.005])
    approach=goal.copy();approach[2]=max(.145,float(m['high'][2])+.04)
    _path(ctx,approach,reference);_path(ctx,goal,reference)
    ctx.grasp_perturbation_applied=perturbed
    result=ctx.arm.grasp();_invalidate(ctx)
    return _grasp_feedback(ctx,result)


def align(ctx,target_name:str,position:str,clearance:str)->str:
    """Move the grasp center above/beside visual target, permitting declared radial tilt.

    clearance: small=0.05 m, medium=0.08 m, large=0.15 m. top uses world vertical
    above the observed top. Other sides follow camera directions at current height.
    """
    distances={'small':.05,'medium':.08,'large':.15}
    if clearance not in distances or position not in {'top','left','right','front','back'}:raise ValueError('Invalid alignment')
    m=_estimate(ctx,target_name);goal=m['center'].copy();c=distances[clearance]
    if position=='top':goal[2]=m['high'][2]+c
    else:
        _refresh(ctx);axis={'left':[-1,0,0],'right':[1,0,0],'front':[0,0,-1],'back':[0,0,1]}[position]
        d=ctx.last_pose_mat[:3,:3]@axis;d[2]=0;d/=np.linalg.norm(d)
        radius=max(np.abs((m['points']-m['center'])@d));goal+=d*(radius+c);goal[2]=_pad(ctx)[2]
    if position=='top':
        # Clear the rim before lateral transport, including when closure only
        # indicates a possible held object. This consumes no contact oracle.
        lift=_pad(ctx);lift[2]=max(lift[2],goal[2],.15)
        if ctx.was_holding:lift[0]=max(.2,lift[0])
        _path(ctx,lift)
    _path(ctx,goal)
    return json.dumps({'center':m['center'].tolist(),'extents':(m['high']-m['low']).tolist(),'motion':'success','radial_tilt_deg':ctx.arm.last_grasp_center_path[-1]['radial_tilt_deg']})


def close_gripper(ctx)->str:
    """Close fingers without repositioning. Aperture obstruction is unconfirmed."""
    _invalidate(ctx);return _grasp_feedback(ctx,ctx.arm.grasp())


def release(ctx)->str:
    """Open fingers and hold position. Any retreat is a separate action."""
    _invalidate(ctx);ctx.was_holding=False
    return ctx.arm.release()


def rotate(ctx,angle_deg:float,axis:str)->str:
    """Rotate about the current TCP around body-frame x/y/z; report actual arrival."""
    _invalidate(ctx);return _move_feedback(ctx,ctx.arm.rotate(angle_deg,axis))


def registry(ctx):
    return {fn.__name__:functools.partial(fn,ctx) for fn in [move,grasp,align,get_position,get_position_and_size,close_gripper,release,rotate,home_pose]}
