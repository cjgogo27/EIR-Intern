"""Geometry-only helpers for a rectangular object's surface and narrow-side grasp."""
import math
import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from real_deploy.lib.safety import SafetyConfig, SafetyGuard


def surface_rectangle(points):
    points=np.asarray(points,float)
    points=points[np.isfinite(points).all(axis=1)]
    if len(points)<100:raise ValueError('药盒表面有效深度不足')
    height=float(np.percentile(points[:,2],80))
    face=points[points[:,2]>=height-.008]
    if len(face)<60:raise ValueError('药盒顶部点数不足')
    rect=cv2.minAreaRect(face[:,:2].astype(np.float32))
    corners=cv2.boxPoints(rect);edges=np.roll(corners,-1,axis=0)-corners
    widths=np.linalg.norm(edges,axis=1);short=edges[int(np.argmin(widths))]
    short=short/np.linalg.norm(short)
    return {'center_m':[float(rect[0][0]),float(rect[0][1]),height],
            'short_width_m':float(min(widths)),'long_width_m':float(max(widths)),
            'short_axis_xy':short.tolist(),'surface_points':len(face)}


def narrow_side_rotation(box, inclination_deg=40):
    y=np.r_[box['short_axis_xy'],0.];long=np.cross(y,[0,0,1])
    if long@np.r_[box['center_m'][:2],0]<0:long=-long
    a=math.radians(inclination_deg);z=math.sin(a)*long+np.array([0,0,-math.cos(a)])
    return np.column_stack([np.cross(y,z),y,z])


def solve_tip_pose(geometry,start,goal_mm,rotation,offset_m):
    cfg=SafetyConfig();margin=math.radians(1);lo=np.asarray(cfg.joint_min_rad)+margin;hi=np.asarray(cfg.joint_max_rad)-margin
    start=np.asarray(start,float);goal=np.asarray(goal_mm,float);R=np.asarray(rotation,float)
    if goal.shape!=(3,) or R.shape!=(3,3) or not np.isfinite(goal).all() or not np.isfinite(R).all():raise ValueError('抓取位姿无效')
    if not np.allclose(R.T@R,np.eye(3),atol=1e-5) or not np.isclose(np.linalg.det(R),1):raise ValueError('抓取旋转无效')
    def residual(q):
        T=geometry.link6_transform(q.tolist());tip=(T@np.r_[offset_m,1])[:3]*1000
        return np.r_[tip-goal,Rotation.from_matrix(R.T@T[:3,:3]).as_rotvec()*100,(q-start)*.02]
    seeds=[start,np.array([math.atan2(goal[1],goal[0]),2.,-1.5,0,1.,-1.])]
    attempts=[least_squares(residual,np.clip(q,lo+1e-6,hi-1e-6),bounds=(lo,hi),max_nfev=600) for q in seeds]
    fit=min(attempts,key=lambda v:np.linalg.norm(residual(v.x)[:6]));errors=residual(fit.x)
    pos=float(np.linalg.norm(errors[:3]));angle=float(np.linalg.norm(errors[3:6])/100*180/np.pi)
    if not fit.success or pos>3 or angle>2:raise ValueError(f'药盒位姿IK误差超限：{pos:.2f}mm / {angle:.2f}度')
    SafetyGuard.check_joint_limits(fit.x.tolist(),cfg)
    return fit.x.tolist(),pos,angle


def visible_edge_translation(reference_bbox, observed_bbox):
    """Fit small translation from current visible outer edges of a known box.

    One edge per axis may be occluded. This only applies to the fixed top
    camera and a box retaining its initial orientation; reject large changes.
    """
    delta=[]
    for axis in (0,1):
        a,span=reference_bbox[axis],reference_bbox[axis+2]
        b,width=observed_bbox[axis],observed_bbox[axis+2]
        if not .45*span<=width<=1.2*span:raise ValueError('当前药盒外缘不足以保持尺寸模型')
        shifts=[b-a,(b+width)-(a+span)]
        shift=sum(shifts)/2 if abs(width-span)<=.15*span else min(shifts,key=abs)
        if abs(shift)>12:raise ValueError('当前药盒外缘位移过大，需重新获取完整盒体')
        delta.append(float(shift))
    if all(observed_bbox[i+2]<.7*reference_bbox[i+2] for i in (0,1)):
        raise ValueError('两个方向均严重遮挡，不能保持盒体模型')
    return delta


def select_narrow_side_rotation(geometry,start,box,offset_m,tip_floor_mm,*,inclination_deg=40,tilt_mode="long_axis",minimum_approach_joint5_deg=0., opening_m=.065):
    """Choose between equivalent finger-axis signs after checking the full approach.

    The two signs exchange the symmetric fingers. Check the requested
    inclination with original joint, link and fingertip clearance checks.
    """
    if not np.isfinite(opening_m) or not 0 < opening_m <= .1:raise ValueError('夹爪规划开口无效')
    surface=np.asarray(box['center_m'])*1000
    goals=[[*surface[:2],160.],[*surface[:2],120.],
           [*surface[:2],max(85.,surface[2]+20)],
           [*surface[:2],surface[2]-18],[*surface[:2],160.],
           [*(surface[:2]*.8),160.]]
    rejected=[]
    for sign in (1,-1):
        candidate={**box,'short_axis_xy':(np.asarray(box['short_axis_xy'])*sign).tolist()}
        R=(narrow_side_rotation(candidate,inclination_deg) if tilt_mode=="long_axis" else radial_short_side_rotation(candidate,inclination_deg));q=list(start);stages=[]
        horizontal_gap_mm=opening_m*1000*float(np.linalg.norm(R[:2,1]))
        if "short_width_m" in box and horizontal_gap_mm<box["short_width_m"]*1000+8:
            rejected.append({"short_axis_sign":sign,"error":"水平开口不足以覆盖药盒短边及8mm余量"});continue
        try:
            for goal in goals:
                target,error,angle=solve_tip_pose(geometry,q,goal,R,offset_m)
                path=geometry.plan_linear_joints(q,target,max_step_rad=.045,min_ee_z_mm=100)
                low=min(geometry.tcp_xyz_mm(p,offset_m)[2]-opening_m*500*abs(geometry.link6_transform(p)[2,1]) for p in [q]+path)
                if low<tip_floor_mm:raise ValueError('候选路径两指最低高度未通过桌面余量检查')
                joint5_min=float(min(abs(math.degrees(p[4])) for p in [q]+path))
                if stages and joint5_min<minimum_approach_joint5_deg:raise ValueError('接近/抬起路径关节5经过近零区域')
                stages.append({'minimum_abs_joint5_deg':joint5_min,'goal_mm':goal,'ik_error_mm':error,'orientation_error_deg':angle,'minimum_finger_z_mm':low})
                q=target
        except ValueError as exc:
            rejected.append({'short_axis_sign':sign,'error':str(exc)});continue
        return R,{'short_axis_sign':sign,'inclination_deg':inclination_deg,'tilt_mode':tilt_mode,'horizontal_opening_mm':horizontal_gap_mm,'checked_stages':stages,'rejected_candidates':rejected}
    raise ValueError('两个对称抓取方向均未通过完整路径检查：'+str(rejected))


def wrist_rectangle_on_plane(mask,bbox,intrinsics,T_base_camera,box):
    """Rectify actual mask pixels before fitting; ranges are along unit rays."""
    x,y,w,h=bbox
    if x<2 or y<2 or x+w>=mask.shape[1]-2 or y+h>=mask.shape[0]-2:raise ValueError('腕部盒体轮廓被图像边界截断')
    yy,xx=np.where(mask[y:y+h,x:x+w]>0)
    if len(xx)<250:raise ValueError('腕部盒体轮廓点不足')
    pixels=np.column_stack([xx+x,yy+y]).astype(float)
    return wrist_rectangle_from_pixels(pixels,intrinsics,T_base_camera,box)


def wrist_rectangle_from_pixels(pixels,intrinsics,T_base_camera,box):
    pixels=np.asarray(pixels,float)
    if pixels.ndim!=2 or pixels.shape[1]!=2 or len(pixels)<250 or not np.isfinite(pixels).all():raise ValueError('腕部轮廓像素无效')
    rays=cv2.undistortPoints(pixels.reshape(-1,1,2),np.asarray(intrinsics['K'],float),np.asarray(intrinsics['D'],float))[:,0]
    directions=np.column_stack([rays,np.ones(len(rays))])
    directions/=np.linalg.norm(directions,axis=1)[:,None]
    directions=directions@T_base_camera[:3,:3].T
    distances=(box['center_m'][2]-T_base_camera[2,3])/directions[:,2]
    if (not np.isfinite(distances).all() or np.any(directions[:,2]>=-.1)
            or np.any(distances<.08) or np.any(distances>1.2)):
        raise ValueError('腕部实际轮廓平面求交无效')
    points=T_base_camera[:3,3]+directions*distances[:,None]
    rect=cv2.minAreaRect(points[:,:2].astype(np.float32))
    corners=cv2.boxPoints(rect)
    edges=np.linalg.norm(np.roll(corners,-1,axis=0)-corners,axis=1)
    measured=sorted(edges);expected=[box['short_width_m']]*2+[box['long_width_m']]*2
    if any(not .65*e<=v<=1.4*e for v,e in zip(measured,expected)):raise ValueError('腕部外轮廓尺寸与当轮测量不一致')
    center=np.r_[rect[0],box['center_m'][2]]
    return center,{'fit_domain':'base XY after actual-pixel plane intersection',
        'range_definition':'Euclidean distance along normalized RGB ray',
        'range_minmax_m':[float(distances.min()),float(distances.max())],
        'reconstructed_edges_m':edges.tolist(),'surface_height_m':box['center_m'][2],
        'observed_pixel_count':len(pixels)}


def radial_short_side_rotation(box,inclination_deg=20):
    """Preserve short-side horizontal projection while allowing uneven finger height."""
    center=np.asarray(box['center_m'],float);radial=center[:2]/np.linalg.norm(center[:2])
    short=np.asarray(box['short_axis_xy'],float);short/=np.linalg.norm(short)
    a=math.radians(inclination_deg)
    z=np.r_[math.sin(a)*radial,-math.cos(a)]
    y=np.r_[short,math.tan(a)*float(short@radial)];y/=np.linalg.norm(y)
    return np.column_stack([np.cross(y,z),y,z])


def select_box_grasp(geometry,start,box,offset_m,tip_floor_mm,*,candidates=None,opening_m=.065):
    failures=[]
    for mode,angle in (candidates if candidates is not None else [('long_axis',30),('long_axis',40),('radial',20),('radial',30)]):
        try:
            R,report=select_narrow_side_rotation(geometry,start,box,offset_m,tip_floor_mm,
                inclination_deg=angle,tilt_mode=mode,minimum_approach_joint5_deg=5.,opening_m=opening_m)
        except ValueError as exc:
            failures.append({'tilt_mode':mode,'inclination_deg':angle,'error':str(exc)});continue
        report['rejected_postures']=failures
        return R,report
    raise ValueError('当轮所有夹持姿态均未通过完整路径检查：'+str(failures))


def checked_pose_path(geometry,start,target,goal_mm,rotation,offset_m,tip_floor_mm,*,opening_m=.065):
    """Plan near-zero joint goals as zero and recheck geometry, never arrival status."""
    if not np.isfinite(opening_m) or not 0 < opening_m <= .1:raise ValueError('夹爪规划开口无效')
    raw=geometry.plan_linear_joints(start,target,max_step_rad=.04,min_ee_z_mm=100)
    band=math.radians(.25);j4_band=math.radians(.3);j6_band=math.radians(.5);path=[];before=list(start);changes=0;heights=[]
    for original in raw:
        q=[0. if abs(v)<(j4_band if i==3 else j6_band if i==5 else band) else v for i,v in enumerate(original)]
        changes+=sum(a!=b for a,b in zip(q,original))
        if max(abs(a-b) for a,b in zip(q,before))<1e-10:continue
        if max(abs(a-b) for a,b in zip(q,before))>.045:raise ValueError('近零目标处理后关节步长超限')
        checked=geometry.plan_linear_joints(before,q,max_step_rad=.045,min_ee_z_mm=100)
        for step in [before]+checked:
            T=geometry.link6_transform(step)
            low=geometry.tcp_xyz_mm(step,offset_m)[2]-opening_m*500*abs(T[2,1]);heights.append(float(low))
            if low<tip_floor_mm:raise ValueError('近零目标处理后两指最低点未通过桌面检查')
        path.append(q);before=q
    if not path:raise ValueError('候选路径没有有效位移')
    T=geometry.link6_transform(path[-1]);position=float(np.linalg.norm(np.array(geometry.tcp_xyz_mm(path[-1],offset_m))-goal_mm))
    angle=float(np.linalg.norm(Rotation.from_matrix(np.asarray(rotation).T@T[:3,:3]).as_rotvec())*180/math.pi)
    if position>3 or angle>2:raise ValueError('近零目标处理后末端位姿误差超限')
    return path,{'zero_band_deg':.25,'j4_zero_band_deg':.3,'j6_zero_band_deg':.5,'modified_joint_values':changes,'ik_error_mm':position,
                 'orientation_error_deg':angle,'minimum_open_finger_z_mm':min(heights)}


def register_visible_top_surface(points,box):
    """Register current depth edges in the known box axes; reject insufficient support."""
    center=np.asarray(box['center_m'],float);points=np.asarray(points,float)
    face=points[np.isfinite(points).all(axis=1)&(abs(points[:,2]-center[2])<.008)]
    if len(face)<60:raise ValueError('当帧顶面深度支持不足')
    short=np.r_[box['short_axis_xy'],0.];short/=np.linalg.norm(short)
    long=np.cross(short,[0,0,1]);translation=np.zeros(3);axes=[]
    for axis,width in [(short,box['short_width_m']),(long,box['long_width_m'])]:
        ends=np.percentile((face-center)@axis,[2,98]);ratio=float((ends[1]-ends[0])/width)
        if not .30<=ratio<=1.15:raise ValueError('当帧顶面边缘覆盖不满足盒体配准')
        shifts=ends-np.array([-width/2,width/2])
        shift=float(shifts.mean() if ratio>=.85 else shifts[np.argmin(abs(shifts))])
        if abs(shift)>.012:raise ValueError('当帧顶面边缘位移超过12mm')
        translation+=axis*shift;axes.append({'visible_fraction':ratio,'edge_shift_m':shift})
    return center+translation,{'current_surface_points':len(face),'axis_registration':axes,
                               'assumption':'initial box dimensions and orientation; current top depth edges locate translation'}
