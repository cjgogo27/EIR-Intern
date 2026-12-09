"""Environment-owned checks against current-trial non-target object bounds.

The geometry interface is label-independent. The current perception adapter
uses the existing object detectors; it is not an arbitrary-object segmenter.
"""
from itertools import product
from pathlib import Path
import hashlib
import json
import math
import numpy as np
from scipy.spatial.transform import Rotation
from real_deploy.lib.multi_object_perception import KINDS, detect_objects, object_mask

ASSET=Path(__file__).resolve().parents[1]/'assets/piper_obstacle_bounds.json'

def corners(bounds):
    b=np.asarray(bounds,float)
    if b.shape!=(2,3) or not np.isfinite(b).all() or np.any(b[1]<b[0]):
        raise ValueError('Invalid obstacle/body bounds')
    return np.array(list(product(*zip(b[0],b[1]))))

def transformed_bounds(bounds,T):
    p=corners(bounds)@T[:3,:3].T+T[:3,3]*1000
    return np.array([p.min(0),p.max(0)])

def bounds_gap(a,b):
    delta=np.maximum(np.asarray(a)[0]-np.asarray(b)[1],np.asarray(b)[0]-np.asarray(a)[1])
    return float(np.linalg.norm(np.maximum(delta,0)))

def collision_bounds_from_detection(frame,hit,T):
    x,y,w,h=hit.bbox
    if x<=1 or y<=1 or x+w>=frame.color.shape[1]-1 or y+h>=frame.color.shape[0]-1:
        raise RuntimeError('Non-target object contour clipped; complete reference needed')
    mask=object_mask(frame.color,hit.label)
    yy,xx=np.where((mask[y:y+h,x:x+w]>0)&(frame.depth[y:y+h,x:x+w]>0));xx+=x;yy+=y
    if len(xx)<80:raise RuntimeError('Non-target object depth insufficient')
    z=frame.depth[yy,xx]*frame.scale_mm/1000
    K=frame.metadata['sdk_post_d2c_camera_parameters']['depthIntrinsic']
    p=(T@np.array([(xx-K['cx'])*z/K['fx'],(yy-K['cy'])*z/K['fy'],z,np.ones(len(z))])).T[:,:3]*1000
    p=p[np.isfinite(p).all(1)&(p[:,2]>-40)&(p[:,2]<250)]
    if len(p)<80:raise RuntimeError('Non-target point cloud outside tabletop workspace')
    lo,hi=np.percentile(p,[1,99],axis=0)
    if np.any(hi-lo>250):raise RuntimeError('Non-target point cloud too dispersed')
    # Extend the observed surfaces down to the table and inflate the unseen
    # sides/depth uncertainty. This is a static, current-trial obstacle model.
    lo[2]=min(-40.,lo[2]);lo-=20.;hi+=20.
    return {'label':hit.label,'bounds_mm':[lo.tolist(),hi.tolist()],
            'detection':hit.as_dict(),'depth_points':len(p),'padding_mm':20.,
            'method':'current RGB-D visible cloud p01/p99, table extension and inflation'}

class SceneObstacleGuard:
    def __init__(self,geometry,tip_offset_m,T_link6_wrist):
        self.geometry=geometry;self.tip_offset_m=tip_offset_m;self.T_link6_wrist=T_link6_wrist
        self.asset=json.loads(ASSET.read_text());self.objects=[];self.initialized=False
        urdf=ASSET.parent/'piper_description.urdf'
        if hashlib.sha256(urdf.read_bytes()).hexdigest()!=self.asset['urdf_sha256']:
            raise ValueError('Obstacle geometry URDF mismatch')

    def observe(self,obs,T_base_top):
        frame=obs.rgbd['top']; updated=[]
        if not self.initialized:
            # Target identification remains owned by the task adapter. In this
            # capsule it is the largest green package, exactly as the task uses.
            for kind in KINDS:
                hits=detect_objects(frame.color,kind,minimum_area=300)
                if kind=='green_package':hits=hits[1:]
                for hit in hits:
                    item=collision_bounds_from_detection(frame,hit,T_base_top)
                    item['id']='non_target_'+str(len(self.objects)+1)
                    item['source_tag']=obs.tag;item['source_refs']=dict(obs.refs)
                    self.objects.append(item)
            self.initialized=True
        else:
            for old in self.objects:
                hits=detect_objects(frame.color,old['label'],minimum_area=300)
                uv=np.array([old['detection']['u'],old['detection']['v']])
                hits.sort(key=lambda h:np.linalg.norm(np.array([h.u,h.v])-uv))
                if not hits or np.linalg.norm(np.array([hits[0].u,hits[0].v])-uv)>50:
                    updated.append({'id':old['id'],'status':'retain_current_trial_static_reference'});continue
                hit=hits[0]
                if hit.area<.7*old['detection']['area']:
                    updated.append({'id':old['id'],'status':'occluded_keep_reference'});continue
                try:new=collision_bounds_from_detection(frame,hit,T_base_top)
                except RuntimeError:
                    updated.append({'id':old['id'],'status':'depth_unreliable_keep_reference'});continue
                # Never shrink the obstacle on partial observations.
                a=np.array(old['bounds_mm']);b=np.array(new['bounds_mm'])
                old['bounds_mm']=[np.minimum(a[0],b[0]).tolist(),np.maximum(a[1],b[1]).tolist()]
                updated.append({'id':old['id'],'status':'visible_bounds_union','source_tag':obs.tag})
        return {'objects':self.objects,'updates':updated,'observation_tag':obs.tag,
                'coverage':'existing green/yellow/red object detectors; unknown shapes not certified',
                'static_scene_assumption':True,'complete_collision_certificate':False}

    def body_bounds(self,q,payload_local=None):
        T=np.eye(4);bounds=self.asset['bounds_mm'];out={'base_link':np.array(bounds['base_link'])}
        for i,(origin,axis,angle) in enumerate(zip(self.geometry.origins,self.geometry.axes,q),1):
            R=np.eye(4);R[:3,:3]=Rotation.from_rotvec(axis*angle).as_matrix();T=T@origin@R
            out['link'+str(i)]=transformed_bounds(bounds['link'+str(i)],T)
        out['gripper_base']=transformed_bounds(bounds['gripper_base'],T)
        for i,rpy in [(1,[math.pi/2,0,0]),(2,[math.pi/2,0,-math.pi])]:
            points=[]
            for travel in [0.,.05]:
                J=np.eye(4);J[:3,:3]=Rotation.from_euler('xyz',rpy).as_matrix();J[2,3]=.1358
                J[:3,3]+=J[:3,:3]@np.array([0,0,travel])
                points.extend(corners(bounds['gripper_link'+str(i)])@J[:3,:3].T+J[:3,3]*1000)
            points=np.array(points);lo=points.min(0);hi=points.max(0)
            hi[2]=max(hi[2],self.tip_offset_m[2]*1000)
            out['gripper_finger_sweep'+str(i)]=transformed_bounds([lo,hi],T)
        # Expanded camera/mount box about the calibrated optical origin;
        # it is a conservative station approximation, not a camera CAD model.
        out['wrist_camera_mount']=transformed_bounds([[-65,-55,-85],[65,55,35]],T@self.T_link6_wrist)
        if payload_local is not None:
            p=np.asarray(payload_local)@T[:3,:3].T+T[:3,3]*1000
            out['carried_target']=np.array([p.min(0)-15,p.max(0)+15])
        return out

    def check_path(self,start,path,*,payload_local=None):
        if not self.initialized:raise RuntimeError('Obstacle scene not initialized before motion')
        if not self.objects:return {'objects':0,'samples':0,'minimum_clearance_mm':None}
        previous=np.asarray(start,float);samples=0;minimum=float('inf')
        previous_bounds=self.body_bounds(previous,payload_local)
        for target in [start,*path]:
            target=np.asarray(target,float)
            if target.shape!=(6,) or not np.isfinite(target).all():raise ValueError('Invalid obstacle path joints')
            count=max(1,math.ceil(float(np.sum(abs(target-previous)))/.005))
            for q in np.linspace(previous,target,count+1):
                current=self.body_bounds(q,payload_local)
                for name,box in current.items():
                    # <= .005 rad total joint change, <1.2 m reach: 7 mm
                    # expansion bounds interpolation plus numerical allowance.
                    prior=previous_bounds[name]
                    sweep=np.array([np.minimum(box[0],prior[0])-7,np.maximum(box[1],prior[1])+7])
                    for obj in self.objects:
                        gap=bounds_gap(sweep,obj['bounds_mm']);minimum=min(minimum,gap)
                        if gap<=0:raise RuntimeError('Non-target obstacle intersects '+name+' swept envelope: '+obj['id'])
                previous_bounds=current;samples+=1
            previous=target
        return {'objects':len(self.objects),'samples':samples,'minimum_clearance_mm':minimum,
                'body_model':'mesh bounding boxes, full gripper stroke, expanded camera, carried target',
                'interpolation_padding_mm':7.,'max_total_joint_increment_rad':.005,
                'complete_collision_certificate':False}

def carried_box_local(runtime):
    d=runtime.trial_data
    if not d.get('closure'):return None
    if any(x.get('stage')=='C_place_release' and x.get('result',{}).get('ok') for x in d.get('gripper',[])):return None
    closing=d['closing_reference'];b=d['box_grasp_geometry'];h=d['grasp_height_profile']['object_height_mm']
    short=np.array(b['short_axis_xy']);long=np.array([-short[1],short[0]])
    center=np.asarray(closing['target_xyz_m'])*1000
    points=[]
    for a,s,z in product([-1,1],[-1,1],[0.,-h]):
        p=center.copy();p[:2]+=a*short*b['short_width_m']*500+s*long*b['long_width_m']*500;p[2]+=z;points.append(p)
    T=runtime.geometry.link6_transform(closing['state']['joints_rad'])
    return (np.array(points)-T[:3,3]*1000)@T[:3,:3]
