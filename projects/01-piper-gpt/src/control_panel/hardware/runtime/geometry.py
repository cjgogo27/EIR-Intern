"""Metric transforms and bounded full-pose Piper IK; hardware-free."""
import itertools,math
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.optimize import least_squares

class Rejected(RuntimeError):pass

def transform(value):
    a=np.asarray(value,float)
    if a.shape!=(4,4) or not np.isfinite(a).all() or not np.allclose(a[3],[0,0,0,1]):raise Rejected('Invalid transform')
    if not np.allclose(a[:3,:3].T@a[:3,:3],np.eye(3),atol=1e-5) or not np.isclose(np.linalg.det(a[:3,:3]),1,atol=1e-5):raise Rejected('Invalid rotation')
    return a

def vector(value):
    a=np.asarray(value,float)
    if a.shape!=(3,) or not np.isfinite(a).all():raise Rejected('Expected finite XYZ')
    return a

def apply(T,xyz):return np.asarray(xyz)@T[:3,:3].T+T[:3,3]

def box_corners(bounds):return np.array(list(itertools.product(*zip(*np.asarray(bounds,float)))))

def continuous_rpy(matrix,reference):
    """Equivalent XYZ Euler chart nearest feedback; never changes the rotation.

    Canonical Euler coordinates jump by 180/360 degrees at chart boundaries.
    The guarded IO accepts Euler step sizes, so select an equivalent chart
    before applying that unchanged guard. Include the free yaw at gimbal lock.
    """
    import warnings
    reference=vector(reference)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',UserWarning)
        xyz=Rotation.from_matrix(matrix).as_euler('xyz',degrees=True)
    candidates=[xyz,np.array([xyz[0]+180,180-xyz[1],xyz[2]+180])]
    if abs(math.cos(math.radians(xyz[1])))<1e-7:
        candidates.extend([np.array([xyz[0]+sign*reference[2],xyz[1],reference[2]]) for sign in [-1,1]])
    equivalent=[]
    for angles in candidates:
        angles=angles+360*np.round((reference-angles)/360)
        if Rotation.from_matrix(Rotation.from_euler('xyz',angles,degrees=True).as_matrix().T@matrix).magnitude()<1e-6:equivalent.append(angles)
    if not equivalent:raise Rejected('No equivalent Euler chart')
    return min(equivalent,key=lambda value:np.max(abs(value-reference)))

class Geometry:
    def __init__(self,legacy,limits,tcp_m,tip_m,bounds,wrist_transform):
        self.fk=legacy;self.lo,self.hi=np.asarray(limits,float).T
        self.tcp=vector(tcp_m);self.tip=vector(tip_m);self.bounds=bounds;self.wrist=transform(wrist_transform)

    def tcp_pose(self,q):
        T=self.fk.link6_transform(list(q));T[:3,3]=apply(T,self.tcp);return T

    def check_joints(self,q):
        q=np.asarray(q,float)
        if q.shape!=(6,) or not np.isfinite(q).all() or np.any(q<self.lo-1e-9) or np.any(q>self.hi+1e-9):raise Rejected('Joint target outside verified limits')
        return q

    def solve(self,start,goal,ori_tol_rad=None,pos_tol_m=.01):
        goal=transform(goal)
        # IK 种子允许贴在限位上（真机会停在那里）；夹进限位内侧再求解。
        seed=np.asarray(start,float).reshape(6)
        if not np.isfinite(seed).all():raise Rejected('Joint seed not finite')
        start=np.clip(seed,self.lo+1e-9,self.hi-1e-9)
        def residual(q):
            T=self.tcp_pose(q)
            return np.r_[(T[:3,3]-goal[:3,3])*1000,Rotation.from_matrix(goal[:3,:3].T@T[:3,:3]).as_rotvec()*150,(q-start)*.1]
        fit=least_squares(residual,np.clip(start,self.lo+1e-7,self.hi-1e-7),bounds=(self.lo,self.hi),max_nfev=220,ftol=1e-10,xtol=1e-10,gtol=1e-10)
        q=np.clip(fit.x,self.lo,self.hi);actual=self.tcp_pose(q)
        pe=float(np.linalg.norm(actual[:3,3]-goal[:3,3]));re=float(Rotation.from_matrix(actual[:3,:3].T@goal[:3,:3]).magnitude())
        if not fit.success or pe>pos_tol_m or re>(math.radians(15) if ori_tol_rad is None else ori_tol_rad):raise Rejected(f'IK rejected: {pe*1000:.2f}mm / {math.degrees(re):.2f}deg')
        return q

    def solve_position(self,start,position,pos_tol_m=.01):
        """Position-only IK: reach the point, whatever orientation results."""
        start=self.check_joints(start);position=vector(position)
        def residual(q):
            T=self.tcp_pose(q)
            return np.r_[(T[:3,3]-position)*1000,(q-start)*.1]
        fit=least_squares(residual,np.clip(start,self.lo+1e-7,self.hi-1e-7),bounds=(self.lo,self.hi),max_nfev=220,ftol=1e-10,xtol=1e-10,gtol=1e-10)
        q=np.clip(fit.x,self.lo,self.hi);pe=float(np.linalg.norm(self.tcp_pose(q)[:3,3]-position))
        if not fit.success or pe>pos_tol_m:raise Rejected('Position IK rejected: %.2fmm'%(pe*1000))
        return q

    def cartesian_path(self,start,goal,max_step_m=.003,max_rotation_deg=2):
        start=self.check_joints(start);initial=self.tcp_pose(start);goal=transform(goal)
        rot=Rotation.from_matrix(initial[:3,:3].T@goal[:3,:3]).as_rotvec()
        n=max(1,math.ceil(np.linalg.norm(initial[:3,3]-goal[:3,3])/max_step_m),math.ceil(np.linalg.norm(rot)/math.radians(max_rotation_deg)))
        if n>300:raise Rejected('Motion primitive exceeds300 checked segments')
        q=start.copy();path=[]
        def pose(a):
            target=initial.copy();target[:3,3]=(1-a)*initial[:3,3]+a*goal[:3,3];target[:3,:3]=initial[:3,:3]@Rotation.from_rotvec(rot*a).as_matrix();return target
        def advance(q,left,right,depth=0):
            try:
                new=self.solve(q,pose(right))
                if np.max(abs(new-q))>.08:raise Rejected('IK branch change or joint step too large')
            except Rejected:
                if depth>=10:raise
                midpoint=(left+right)/2
                q=advance(q,left,midpoint,depth+1)
                return advance(q,midpoint,right,depth+1)
            if len(path)>=2000:raise Rejected('Adaptive IK path exceeds2000 checked segments')
            path.append(new.tolist());return new
        left=0.
        for a in np.linspace(1/n,1,n):q=advance(q,left,float(a));left=float(a)
        return path

    def pose_path(self,start,goal,allow_joint_route=True):
        try:return self.cartesian_path(start,goal),'cartesian'
        except Rejected as exc:
            if not allow_joint_route:raise
            # Historical Piper primitives also use bounded joint interpolation
            # to a full-pose IK solution. The caller MUST collision-check this
            # whole alternative route before any hardware dispatch.
            target=self.solve(start,goal)
            path=self.fk.plan_linear_joints(list(start),target.tolist(),max_step_rad=.04,min_ee_z_mm=100.)
            return path,'checked_joint_route: '+str(exc)

    def guarded_joint_path(self,start,path,guard,feedback_xyz_mm,feedback_rpy_deg):
        """Preflight EVERY IO guard before dispatch; refine, never widen limits."""
        start=self.check_joints(start);first=self.fk.link6_transform(start)
        if np.linalg.norm(first[:3,3]*1000-vector(feedback_xyz_mm))>3:raise Rejected('FK/controller position disagreement exceeds3mm')
        if Rotation.from_matrix(Rotation.from_euler('xyz',feedback_rpy_deg,degrees=True).as_matrix().T@first[:3,:3]).magnitude()>math.radians(2):raise Rejected('FK/controller rotation disagreement exceeds2degrees')
        output=[];previous=start;xyz=vector(feedback_xyz_mm);rpy=vector(feedback_rpy_deg)
        def advance(q,target,xyz,rpy,depth=0):
            target=self.check_joints(target);T=self.fk.link6_transform(target);new_xyz=T[:3,3]*1000;new_rpy=continuous_rpy(T[:3,:3],rpy)
            # A workspace failure cannot be cured by refining this segment.
            guard.check_ee_workspace(new_xyz.tolist(),guard.cfg)
            try:
                guard.gate_joint_move(q.tolist(),target.tolist())
                guard.gate_ee_move(xyz.tolist(),new_xyz.tolist(),rpy.tolist(),new_rpy.tolist())
            except ValueError:
                if depth>=12:raise Rejected('Path cannot satisfy unchanged IO step guards')
                q,xyz,rpy=advance(q,(q+target)/2,xyz,rpy,depth+1)
                return advance(q,target,xyz,rpy,depth+1)
            if len(output)>=4000:raise Rejected('Guarded path exceeds4000 checked segments')
            output.append(target.tolist());return target,new_xyz,new_rpy
        for target in path:previous,xyz,rpy=advance(previous,np.asarray(target,float),xyz,rpy)
        return output

    def bodies(self,q,opening_m=.1):
        if not math.isfinite(opening_m) or not 0<=opening_m<=.1:raise Rejected('Invalid collision-envelope opening')
        T=np.eye(4);out={}
        for i,(origin,axis,angle) in enumerate(zip(self.fk.origins,self.fk.axes,q),1):
            R=np.eye(4);R[:3,:3]=Rotation.from_rotvec(axis*angle).as_matrix();T=T@origin@R
            out['link'+str(i)]=apply(T,box_corners(np.asarray(self.bounds['link'+str(i)])/1000))
        out['gripper_base']=apply(T,box_corners(np.asarray(self.bounds['gripper_base'])/1000))
        for i,rpy in [(1,[math.pi/2,0,0]),(2,[math.pi/2,0,-math.pi])]:
            R=Rotation.from_euler('xyz',rpy).as_matrix();points=[]
            for travel in [0,opening_m/2]:
                pts=box_corners(np.asarray(self.bounds['gripper_link'+str(i)])/1000)@R.T+np.array([0,0,.1358])+R@np.array([0,0,travel]);points.extend(pts)
            out['finger'+str(i)]=apply(T,np.array(points))
        out['wrist_camera']=apply(T@self.wrist,box_corners([[-.065,-.055,-.085],[.065,.055,.035]]))
        out['measured_tip']=apply(T,self.tip[None,:])
        return out

    def check_path(self,start,path,T_base_table,obstacles=(),uncertainty_m=.005,margin_m=.005,contact_target=None,opening_m=.1,table_plane_base=None,object_uncertainty_m=None):
        inv=np.linalg.inv(transform(T_base_table));minimum=math.inf;previous=np.asarray(start,float)
        for target in [start,*path]:
            target=self.check_joints(target);n=max(1,math.ceil(np.max(abs(target-previous))/.004))
            for q in np.linspace(previous,target,n+1):
                for name,cloud in self.bodies(q,opening_m).items():
                    pts=apply(inv,cloud)
                    if name!='link1':
                        if table_plane_base is None:low=float(pts[:,2].min())
                        else:
                            a,b,c=vector(table_plane_base);low=float(np.min(cloud[:,2]-a*cloud[:,0]-b*cloud[:,1]-c)/math.sqrt(1+a*a+b*b))
                        minimum=min(minimum,low)
                        if low<uncertainty_m+margin_m:raise Rejected(f'Table clearance rejected for {name}: {low*1000:.1f}mm')
                    lo,hi=pts.min(0),pts.max(0)
                    for item in obstacles:
                        if contact_target==item['name'] and (name.startswith('finger') or name=='measured_tip'):continue
                        b=np.array(item['bounds_table_m']);pad=(uncertainty_m if object_uncertainty_m is None else object_uncertainty_m)+margin_m
                        if np.all(hi+pad>=b[0]) and np.all(lo-pad<=b[1]):raise Rejected('Obstacle intersects '+name+': '+item['name'])
            previous=target
        return {'minimum_table_clearance_m':minimum,'uncertainty_m':uncertainty_m,'margin_m':margin_m}
