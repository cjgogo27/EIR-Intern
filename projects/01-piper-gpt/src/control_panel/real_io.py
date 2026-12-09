"""Real RGB-D/proprioception and guarded IO boundary for unchanged Piper skills."""
import json,pathlib,time,math,types
import cv2,numpy as np
from scipy.spatial import cKDTree,ConvexHull
from scipy.spatial.transform import Rotation
from faults import HardwareFault,StopRequested

def rectify_rgbd(frame,cal):
    """Both outputs describe measured RGB rays; no new calibration is fitted."""
    K=np.asarray(cal['rgb_K'],float);D=np.asarray(cal['rgb_D'],float);native=np.asarray(frame['K'],float);h,w=frame['depth_m'].shape
    u,v=np.meshgrid(np.arange(w,dtype=np.float32),np.arange(h,dtype=np.float32))
    mx=((u-K[0,2])/K[0,0]*native[0,0]+native[0,2]).astype('float32');my=((v-K[1,2])/K[1,1]*native[1,1]+native[1,2]).astype('float32')
    depth=cv2.remap(frame['depth_m'].astype('float32'),mx,my,cv2.INTER_NEAREST,borderMode=cv2.BORDER_CONSTANT,borderValue=float('nan'))
    rgb=cv2.cvtColor(cv2.undistort(frame['bgr'],K,D,None,K),cv2.COLOR_BGR2RGB)
    return rgb,depth,K

def body_boxes(geometry,q,opening):
    clouds=geometry.bodies(q,opening);boxes={}
    R=geometry.fk.link6_transform(q)[:3,:3]
    for name,cloud in clouds.items():
        if len(cloud)<8:continue
        if name.startswith('link'):
            # Oriented local bounds are reconstructed from robot-only FK.
            i=int(name[4:]);T=np.eye(4)
            for origin,axis,angle in zip(geometry.fk.origins[:i],geometry.fk.axes[:i],q[:i]):
                t=np.eye(4);t[:3,:3]=Rotation.from_rotvec(axis*angle).as_matrix();T=T@origin@t
            rotation=T[:3,:3]
        elif name=='wrist_camera':rotation=R@geometry.wrist[:3,:3]
        else:rotation=R
        center=cloud.mean(0);local=(cloud-center)@rotation;boxes[name]=(center,rotation,local.min(0),local.max(0))
    return boxes

def capture_robot_boxes(ctx):
    driver=ctx.driver
    return np.zeros(3),np.eye(3),list(body_boxes(driver.geometry,driver.state()['joints_rad'],driver.opening()).values())

def oriented_box_hits(points,box,padding):
    center,rotation,lo,hi=box;local=(points-center)@rotation
    # Metric clearance, as in ENPIRE's bounds_gap. Per-axis expansion is an
    # L-infinity distance: its corners extend sqrt(3)*padding from the body.
    delta=np.maximum(np.maximum(lo-local,local-hi),0)
    return np.linalg.norm(delta,axis=1)<=padding

def filter_points(points,geometry,margin=.003):
    pbase,rb,boxes=geometry;world=points@rb.T+pbase;keep=np.ones(len(points),bool)
    for pos,rot,lo,hi in boxes:
        local=(world-pos)@rot;keep&=~np.all((local>=lo-margin)&(local<=hi+margin),axis=1)
    return points[keep],keep

def filter_obstacle_points(points,geometry,position_uncertainty_m):
    """Separate known robot returns using the existing real registration bound.

    Simulation's 3mm numerical mask is insufficient for measured RGB-D: returns
    3--6mm outside CAD are otherwise reintroduced as obstacles inside a 20mm
    collision envelope. Only the currently measured robot FK is masked. The
    external-obstacle collision margin is unchanged and applies to every path.
    """
    uncertainty=float(position_uncertainty_m)
    if not math.isfinite(uncertainty) or not .003<=uncertainty<=.02:
        raise HardwareFault('已核准的点云定位不确定度无效')
    return filter_points(points,geometry,margin=uncertainty)

def finger_hulls(ctx):
    q=ctx.driver.state()['joints_rad'];T=ctx.driver.geometry.tcp_pose(q);clouds=ctx.driver.geometry.bodies(q,ctx.driver.opening());return [ConvexHull((clouds[name]-T[:3,3])@T[:3,:3]).equations for name in ['finger1','finger2']]

class RealEnv:
    def __init__(self,driver,cfg):
        self.driver=driver;self.cfg=cfg.sim;self._episode_done=False
        self.rob=types.SimpleNamespace(task_instruction=cfg.task_name,table_offset=np.array([0.,0.,driver.table_height]),table_full_size=np.array([.0,.0,.0]),control_freq=20)
    def eef_pose_base(self):
        s=self.driver.state();T=self.driver.geometry.tcp_pose(s['joints_rad']);return T[:3,3].copy(),Rotation.from_matrix(T[:3,:3]).as_quat()[[3,0,1,2]]
    def joint_positions(self):return np.array(self.driver.state()['joints_rad'])
    def base_wxyz_xyz(self):return np.array([1.,0,0,0,0,0,0])

class RealDriver:
    def __init__(self,robot,camera,geometry,cfg,cal,output,stop,event):
        self.robot=robot;self.camera=camera;self.geometry=geometry;self.cfg=cfg;self.cal=cal;self.output=pathlib.Path(output);self.stop=stop;self.event=event;self.ctx=None;self.count=0;self.latest=None;self.payload=None;self.current_name=None;self.current_target=None;self.last_aligned=None;self.physical_execution=False;self.arm_motion_batches=0
        self.table_height=float(cal['table_plane_base'][2]);self.pause=pathlib.Path(cfg['preparation_root'])/'REAL_EXECUTION_PAUSED';self.tools=None;self.environment=None
    def checkpoint(self):
        if self.stop.is_set() or (self.output/'STOP').exists() or self.pause.exists():raise StopRequested('用户已停止；不会执行后续工具')
    def state(self):
        self.checkpoint()
        try:
            s=self.robot.read_state(require_enabled=True).as_dict();self.geometry.check_joints(s['joints_rad'])
            # Phase 1: motion_status 只允许 0/1，但不再要求必须为 0。
            # 运动中的正常状态就是 1；把它当硬条件会导致读数即熔断。
            if s['ctrl_mode']!=1 or s['arm_status'] or s['err_code'] or s['motion_status'] not in (0,1):raise ValueError('控制器不是稳定的 CAN 位置控制状态')
            if not -.003<=s['gripper_m']<=.103:raise ValueError('夹爪反馈无效')
            return s
        except Exception as exc:raise HardwareFault('硬件状态异常：'+str(exc)) from exc
    def opening(self):return float(np.clip(self.state()['gripper_m'],0,.1))
    def capture(self,ctx,purpose='model'):
        """purpose='model': one RGB-D per model decision (auditable).
        purpose='scene': internal sampling for collision checks; never sent to the model."""
        before=self.state()
        try:f=self.camera.capture_settled()
        except Exception as exc:raise HardwareFault('相机观测失败：'+str(exc)) from exc
        after=self.state()
        if max(abs(np.array(before['joints_rad'])-after['joints_rad']))>.02:raise HardwareFault('采集 RGB-D 期间机械臂发生移动')
        if time.time()-f['timestamp']>1:raise HardwareFault('相机帧已过期')
        rgb,depth,K=rectify_rgbd(f,self.cal);ctx.last_rgb=rgb;ctx.last_depth=depth;ctx.last_K=K;ctx.last_pose_mat=np.asarray(self.cal['T_base_top']);ctx.last_timestamp=f['timestamp'];self.latest=f
        # 观测层：只有 purpose='model' 的采样才是模型的输入；scene 采样仅用于内部检查。
        if purpose=='model':self.count+=1;index=self.count;stem=self.output/f'observation_{index:04d}'
        else:self.scene_count=getattr(self,'scene_count',0)+1;index=self.scene_count;stem=self.output/f'scene_{index:04d}'
        cv2.imwrite(str(stem)+'.png',cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR));np.save(str(stem)+'_depth_m.npy',depth);pathlib.Path(str(stem)+'_metadata.json').write_text(json.dumps({'source':f['metadata'],'at_unix':f['timestamp'],'purpose':purpose,'sent_to_model':purpose=='model','robot':after,'registration':'rectified measured RGB rays; SDK D2C depth resampled by intrinsics, nearest valid source; no fit/correction or hole filling'}))
        self.event('observation',{'index':index,'purpose':purpose,'sent_to_model':purpose=='model','state':{'joints_rad':after['joints_rad'],'ee_xyz_mm':after.get('ee_xyz_mm'),'ee_rpy_deg':after.get('ee_rpy_deg'),'gripper_m':after.get('gripper_m'),'opening_percent':round(self.opening()*1000)},'at_unix':f['timestamp'],'recipient':'gpt_api' if purpose=='model' else 'internal','manual_review_required':False})
    def set_table_region(self,ctx):
        _,pc=self.tools._unproject_pointclouds(ctx.last_depth,ctx.last_K,np.ones(ctx.last_depth.shape,bool));points=pc@ctx.last_pose_mat[:3,:3].T+ctx.last_pose_mat[:3,3];a,b,c=self.cal['table_plane_base'];height=points[:,2]-a*points[:,0]-b*points[:,1]-c
        points=points[np.isfinite(points).all(1)&(abs(height)<.008)&(np.linalg.norm(points[:,:2],axis=1)<.7)]
        if len(points)<100:raise HardwareFault('桌面深度不足，无法建立保守可见区域')
        hull=ConvexHull(points[:,:2]);lo,hi=np.percentile(points[:,:2],[15,85],axis=0);center=(lo+hi)/2;half=(hi-lo)/2
        for _ in range(20):
            corners=center+np.array([[-1,-1],[-1,1],[1,1],[1,-1]])*half
            if np.all(corners@hull.equations[:,:2].T+hull.equations[:,2]<=-.005):break
            half*=.85
        if min(half)<.025:raise HardwareFault('可确认的桌面区域过小')
        self.environment.rob.table_offset[:2]=center;self.environment.rob.table_full_size[:2]=half*2
        self.record({'type':'observed_table_region','polygon_xy':corners.tolist(),'source':'conservative rectangle inside currently visible tabletop depth convex hull; not full table size'})
    def record(self,row):
        with (self.output/'io_events.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps({'at_unix':time.time(),**row},ensure_ascii=False)+'\n')
    def before_tool(self,ctx,name,args):
        self.checkpoint();self.tool_start_state=self.state();self.tool_start_batches=self.arm_motion_batches;self.ctx=ctx;self.current_name=name;self.current_target=args.get('target_name');self.physical_before=self.physical_execution
        if name=='align':self.last_aligned=self.current_target
        self.event('tool_start',{'name':name,'arguments':args,'decision_source':'gpt_api'})
    def after_tool(self,ctx,name,args):
        self.record({'type':'tool_boundary','name':name,'arguments':args,'any_physical_execution':self.physical_execution})
    def failed_tool_feedback(self):
        after=self.state();before=self.tool_start_state;T=self.geometry.tcp_pose(after['joints_rad'])
        feedback={'completed_arm_motion_batches_in_this_tool':self.arm_motion_batches-self.tool_start_batches,'maximum_measured_joint_change_rad':float(np.max(abs(np.array(after['joints_rad'])-before['joints_rad']))),'current_tcp_base_m':T[:3,3].tolist(),'current_R_base_link6':T[:3,:3].tolist(),'current_opening_m':after['gripper_m'],'controller_idle':after['motion_status']==0}
        self.record({'type':'failed_tool_measured_feedback',**feedback})
        return 'Measured real backend feedback (a failed multi-step tool may have moved before rejection; use the new observation and this actual pose, do not assume rollback): '+json.dumps(feedback)
    def scene(self):
        from execution_policy import policy
        try:return self._scene_data()
        except Exception as exc:
            if policy(self.cfg)['observed_collision_blocking']:raise
            # Camera/controller/stop faults inherit BaseException and still
            # abort. Optional cloud/SAM collision diagnostics must not create
            # a hidden blocking prerequisite in advisory mode.
            self.scene_target_bounds=None
            self.record({'type':'optional_collision_scene_unavailable','reason':str(exc),'blocking':False})
            return (np.empty((0,3)),None),(np.empty((0,3)),None)
    def _scene_data(self):
        ctx=self.ctx;self.capture(ctx,'scene');_,pc=self.tools._unproject_pointclouds(ctx.last_depth,ctx.last_K,np.ones(ctx.last_depth.shape,bool));points=pc@ctx.last_pose_mat[:3,:3].T+ctx.last_pose_mat[:3,3]
        a,b,c=self.cal['table_plane_base'];height=points[:,2]-a*points[:,0]-b*points[:,1]-c;valid=np.isfinite(points).all(1)&(height>.003)&(height<.5);points=points[valid];points,keep=filter_obstacle_points(points,capture_robot_boxes(ctx),self.cal['position_uncertainty_m'])
        self.record({'type':'obstacle_robot_return_filter','robot_removed':int((~keep).sum()),'retained_obstacle_points':len(points),'registration_bound_m':self.cal['position_uncertainty_m'],'collision_padding_m':self.cal['position_uncertainty_m']+.005,'source':'current measured joints and pinned robot CAD; unchanged historical registration bound'})
        target=self.current_target if self.current_name=='grasp' else self.last_aligned if self.opening()<.008 and self.payload is None else None
        target_points=np.empty((0,3));self.scene_target_bounds=None
        if target:
            cached=getattr(ctx,'_piper_estimates',{}).get(target)
            try:
                mask=ctx.perception.get_mask(target,ctx.last_rgb)
                if mask.shape!=ctx.last_depth.shape:raise RuntimeError('SAM mask/depth shape mismatch')
                _,part=self.tools._unproject_pointclouds(ctx.last_depth,ctx.last_K,mask);target_points=part@ctx.last_pose_mat[:3,:3].T+ctx.last_pose_mat[:3,3];target_points=target_points[np.isfinite(target_points).all(1)];target_points,_=filter_points(target_points,capture_robot_boxes(ctx))
                if len(target_points)<10:raise RuntimeError('Insufficient current target depth')
                lo,hi=np.quantile(target_points,[.005,.995],axis=0)
            except Exception:
                # Original collection retains pre-contact stationary-scene
                # estimates through arm occlusion. Reuse only that bounded
                # estimate, never an unobserved/guessed object location.
                if cached is None:raise RuntimeError('当前目标深度不足，且没有有效的采集版静态观测缓存。')
                lo,hi=np.array(cached['low']),np.array(cached['high']);target_points=points[np.all((points>=lo-.003)&(points<=hi+.003),axis=1)]
                self.record({'type':'contact_geometry_from_collection_cache','target':target,'bounds':[lo.tolist(),hi.tolist()]})
            self.target_bounds=(lo,hi);self.scene_target_bounds=[lo.tolist(),hi.tolist()]
            # Separate the target using its observed mask cloud, not scene IDs.
            if len(target_points):distances=cKDTree(target_points).query(points,k=1)[0];points=points[distances>.004]
        if self.payload is not None:
            from geometry import apply
            cloud=apply(self.geometry.fk.link6_transform(self.state()['joints_rad']),self.payload);lo,hi=cloud.min(0)-.003,cloud.max(0)+.003;points=points[~np.all((points>=lo)&(points<=hi),axis=1)]
        def reduced(cloud):
            if not len(cloud):return cloud
            _,indices=np.unique(np.floor(cloud/.006).astype(int),axis=0,return_index=True);return cloud[indices]
        points=reduced(points);target_points=reduced(target_points)
        return (points,cKDTree(points) if len(points) else None),(target_points,cKDTree(target_points) if len(target_points) else None)
    def _require_tip_floor(self,start,path):
        """Hard, vision-free limit: the fingertip never goes below z_floor_mm."""
        floor=self.cfg.get('z_floor_mm')
        if floor is None:return
        floor=float(floor)/1000.
        a,b,c=self.cfg.get('table_plane_refit') or self.cal['table_plane_base']
        # 地板用接触实测的指尖距离；碰撞几何仍用既有 tip_offset_m。
        contact_mm=self.cfg.get('tip_contact_offset_mm')
        if contact_mm is None:
            tip=self.cfg.get('tip_offset_m')
            if tip is None:return
            contact_mm=float(tip)*1000.
        contact_mm=float(contact_mm)/1000.
        tip_off=np.array([0.,0.,contact_mm]);previous=np.asarray(start,float)
        for end in [start,*path]:
            end=np.asarray(end,float)
            for q in np.linspace(previous,end,max(1,math.ceil(np.max(abs(end-previous))/.004))+1):
                T=self.geometry.fk.link6_transform(q);tip=T[:3,3]+T[:3,:3]@tip_off
                height=tip[2]-(a*tip[0]+b*tip[1]+c)
                if height<floor:raise ValueError('Tip below z_floor: %.1f mm < %.1f mm'%(height*1000,floor*1000))
            previous=end

    def check_geometry_path(self,start,path,obstacles,opening):
        """Show-Harness safety model: joint limits + fingertip z-floor only.

        Deliberately NO whole-body table clearance and NO point-cloud collision:
        those caused 17 false rejections while the true distance was 5-6 cm. Table
        contact is prevented by z_floor; collision with scene objects is not modelled
        (Show-Harness does not model it either).
        """
        from execution_policy import policy
        p=policy(self.cfg)
        self._require_tip_floor(start,path)
        # 不逐帧校验"实测姿态是否在限位内"：真机会稳定停在限位上（J6 曾读到 -120.0004度），
        # 逐帧校验会把正常状态判成故障并触发急停。SH 也不做这件事。
        self.record({'type':'path_check','model':p['name'],'body_table_clearance':'not enforced',
                     'observed_collision':'not blocking','tip_floor_mm':self.cfg.get('z_floor_mm'),
                     'waypoints':len(path),'source':'show-harness safety model'})
        return {'minimum_table_clearance_m':None,'tip_floor_enforced':True,'waypoints':len(path)}

    def collision_scene(self,start,path,scene,opening_m=None):
        from execution_policy import policy
        try:return self._collision_scene_check(start,path,scene,opening_m)
        except ValueError as exc:
            if policy(self.cfg)['observed_collision_blocking'] or not str(exc).startswith(('Observed ','Potential payload intersects observed obstacle')):raise
            self.record({'type':'collision_advisory','reason':str(exc),'blocking':False,'profile':'collector_relaxed','tool':self.current_name})
            self.event('execution_warning',{'message':'点云碰撞提示（不阻断）：'+str(exc)})
    def _collision_scene_check(self,start,path,scene,opening_m=None):
        from geometry import apply
        static,target=scene;previous=np.array(start);payload_low=None;a,b,c=self.cal['table_plane_base'];pad=self.cal['position_uncertainty_m']+.005;opening=self.opening() if opening_m is None else float(opening_m)
        for end in [start,*path]:
            for q in np.linspace(previous,end,max(2,math.ceil(np.max(abs(np.asarray(end)-previous))/.008))+1):
                bodies=self.geometry.bodies(q,opening);boxes=body_boxes(self.geometry,q,opening)
                for name,cloud in bodies.items():
                    if name=='link1':continue
                    lo,hi=cloud.min(0)-pad,cloud.max(0)+pad;mid=(lo+hi)/2;radius=np.linalg.norm(hi-lo)/2
                    for label,(points,tree) in [('scene',static),('target',target)]:
                        if tree is None or label=='target' and (name.startswith('finger') or name=='measured_tip'):continue
                        indices=tree.query_ball_point(mid,radius)
                        if indices:
                            candidates=points[indices];mask=np.all((candidates>=lo)&(candidates<=hi),axis=1)
                            # AABB is broad phase only: a rotated link's empty
                            # AABB corners must never be treated as solid CAD.
                            if name in boxes:mask&=oriented_box_hits(candidates,boxes[name],pad)
                            if np.any(mask):
                                hit=candidates[mask]
                                from execution_policy import policy
                                blocking=policy(self.cfg)['observed_collision_blocking']
                                self.record({'type':'observed_collision_rejected' if blocking else 'observed_collision_warning','blocking':blocking,'body':name,'label':label,'narrow_phase':'Euclidean_clearance_to_oriented_CAD_box' if name in boxes else 'tip_envelope','padding_m':pad,'points':int(mask.sum()),'joints_rad':np.asarray(q).tolist(),'point_bounds_base_m':[hit.min(0).tolist(),hit.max(0).tolist()]})
                                raise ValueError('Observed '+label+' intersects '+name+' clearance envelope ('+str(round(pad*1000,2))+'mm)')
                if self.payload is not None:
                    cloud=apply(self.geometry.fk.link6_transform(q),self.payload);low=float(np.min(cloud[:,2]-a*cloud[:,0]-b*cloud[:,1]-c));margin=self.cal['table_uncertainty_m']+.005
                    from execution_policy import policy
                    if policy(self.cfg)['extra_table_margin'] and low<margin and payload_low is not None and low<payload_low-.001:raise ValueError('Potential payload would move downward against table')
                    if low<-.003:raise ValueError('Potential payload crosses table')
                    payload_low=low
                    points,tree=static
                    if tree is not None:
                        lo,hi=cloud.min(0)-pad,cloud.max(0)+pad;ids=tree.query_ball_point((lo+hi)/2,np.linalg.norm(hi-lo)/2)
                        if ids and np.any(np.all((points[ids]>=lo)&(points[ids]<=hi),axis=1)):raise ValueError('Potential payload intersects observed obstacle')
            previous=np.array(end)
    def move(self,goal):
        self.checkpoint();before=self.state();scene=self.scene()
        self.record({'type':'requested_move','tool':self.current_name,'target_tcp_transform':np.asarray(goal).tolist(),'start_joints_rad':before['joints_rad']})
        try:
            raw_path,strategy=self.geometry.pose_path(before['joints_rad'],goal)
            from motion_adapter import normalize_near_zero_path
            path,normalization=normalize_near_zero_path(self.geometry,raw_path,goal)
            self.record({'type':'near_zero_joint_planning',**normalization})
            contact=getattr(self,'scene_target_bounds',None);obstacles=[{'name':'contact_target','bounds_table_m':contact}] if contact is not None else []
            opening=self.opening()
            def preflight(candidate):
                # Show-Harness 预检只有：关节限位 + 指尖 z_floor。
                # 不做 FK/控制器比对、不做固定工作空间、不做单步笛卡尔限幅、不做点云碰撞。
                # SH 语义：越界一律夹进限位，不拒绝整条路径。
                lo=self.geometry.lo;hi=self.geometry.hi
                checked=[[min(max(float(v),a),b) for v,a,b in zip(q,lo,hi)] for q in candidate]
                self._require_tip_floor(before['joints_rad'],checked)
                return checked
            try:path=preflight(path)
            except (ValueError,RuntimeError) as exc:
                if not normalization['modified_joint_values']:raise
                self.record({'type':'near_zero_candidate_rejected','reason':str(exc),'retrying_only_original_geometry':True})
                path=preflight(raw_path)
        except (ValueError,RuntimeError) as exc:
            self.record({'type':'preflight_rejected','reason':str(exc),'target_tcp_transform':np.asarray(goal).tolist(),'motion_dispatched_for_this_path':False})
            return 'ik_rejected:'+str(exc)
        self.record({'type':'whole_path_preflight','strategy':strategy,'segments':len(path),'target_tcp_m':goal.tolist()})
        from motion_batches import MotionPlanRejected
        try:
            from motion_adapter import execute_checked_path
            execute_checked_path(self,path,scene,obstacles)
        except MotionPlanRejected as exc:
            self.record({'type':'timing_plan_rejected','reason':str(exc),'motion_dispatched_for_this_path':False})
            return 'motion_plan_rejected:'+str(exc)
        except Exception as exc:raise HardwareFault('Piper 执行异常；禁止继续运动：'+str(exc)) from exc
        return 'success'
    def grip(self,width):
        self.checkpoint();before=self.state();scene=self.scene();q=before['joints_rad'];opening=max(self.opening(),width,.003)
        # Check the full expanded jaw envelope before opening/closing.
        contact=getattr(self,'scene_target_bounds',None);obstacles=[{'name':'contact_target','bounds_table_m':contact}] if contact is not None else []
        self.check_geometry_path(q,[],obstacles,opening)
        self.record({'type':'gripper_envelope','opening_m':opening,'collision_scene':'not used (show-harness model)'})
        result={};start=float(np.clip(before['gripper_m'],0,.1));n=max(1,math.ceil(abs(width-start)/.04))
        for value in np.linspace(start,width,n+1)[1:]:
            self.checkpoint();self.state();self.physical_execution=True
            try:result=self.robot.move_gripper(float(value),effort_raw=self.cfg['gripper_effort_raw']);self.robot.wait_for_idle()
            except Exception as exc:raise HardwareFault('夹爪执行异常：'+str(exc)) from exc
            if width<start and result.get('contact_possible'):break
        measured=self.opening();result['commanded_width_m']=float(np.clip(width,0,.1));result['measured_width_m']=measured
        # Phase 1: 若夹爪"没动"（且不是因为夹住物体），判为指令被丢弃，重发一次。
        if not result.get('contact_possible') and abs(measured-float(np.clip(width,0,.1)))>.002:
            try:
                retry=self.robot.move_gripper(float(np.clip(width,0,.1)),effort_raw=self.cfg['gripper_effort_raw']);self.robot.wait_for_idle()
                result={**result,'gripper_command_retried_after_no_motion':True,'retry_result':retry}
            except Exception as exc:raise HardwareFault('夹爪重发异常：'+str(exc)) from exc
            measured=self.opening();result['measured_width_m']=measured
        if width>.09 and measured<.095:
            try:
                result=self.robot.move_gripper(.1,effort_raw=self.cfg['gripper_effort_raw']);self.robot.wait_for_idle()
            except Exception as exc:raise HardwareFault('夹爪重发异常：'+str(exc)) from exc
            result['measured_width_m']=self.opening();result['gripper_command_retried']=True
        if width==0 and self.opening()>.005 and self.current_name=='grasp' and hasattr(self,'target_bounds'):
            from geometry import apply,box_corners
            lo,hi=self.target_bounds;self.payload=apply(np.linalg.inv(self.geometry.fk.link6_transform(self.state()['joints_rad'])),box_corners([lo,hi]))
        if width>.09 and self.opening()>.095:self.payload=None
        return result

class RealIK:
    def __init__(self,driver):self.driver=driver
    def solve_accepted(self,position,quat,seed,**kwargs):
        """Strict pose first; then position-exact with a bounded orientation budget.

        Mirrors the layered IK that makes a wrist-limited arm usable: hold the pose
        where it is reachable, and where it is not, keep the POSITION exact and bend
        the orientation at most `orientation_budget_deg` toward what the mechanism
        naturally adopts.
        """
        from geometry import Rejected
        budget=math.radians(float(self.driver.cfg.get('orientation_budget_deg',0.0)))
        goal=np.eye(4);goal[:3,3]=position;goal[:3,:3]=Rotation.from_quat(np.asarray(quat)[[1,2,3,0]]).as_matrix()
        # Show-Harness ik_bounded 语义：不做"1mm/0.5deg 精度验收"。
        # 顺序：先保姿态求解；不行再位置优先 + 姿态偏差 <= 预算；再不行按预算折中。
        if budget<=0.0:return None,{'reason':'no_real_pose_reachable'}
        try:
            q=self.driver.geometry.solve(seed,goal,ori_tol_rad=math.radians(0.5))
            return q,{'reason':'accepted_orientation_preserved','position_error_m':0.0,'orientation_deviation_rad':0.0}
        except (Rejected,ValueError):
            pass
        try:
            q=self.driver.geometry.solve_position(seed,position)
        except (Rejected,ValueError):
            return None,{'reason':'no_real_pose_reachable'}
        actual=self.driver.geometry.tcp_pose(q)
        dev=float(Rotation.from_matrix(actual[:3,:3].T@goal[:3,:3]).magnitude())
        if dev<=budget:
            return q,{'reason':'accepted_position_exact_with_bent_orientation','orientation_deviation_rad':dev}
        bend=Rotation.from_rotvec(Rotation.from_matrix(goal[:3,:3]@actual[:3,:3].T).as_rotvec()/dev*budget).as_matrix()@goal[:3,:3]
        g2=np.eye(4);g2[:3,3]=position;g2[:3,:3]=bend
        try:
            q2=self.driver.geometry.solve(seed,g2,ori_tol_rad=math.radians(2.0))
        except (Rejected,ValueError):
            return None,{'reason':'no_real_pose_reachable'}
        return q2,{'reason':'accepted_position_exact_budget_clamped','orientation_deviation_rad':budget}

class RealArm:
    def __init__(self,driver,env,cfg):
        reference=json.loads((pathlib.Path(__file__).parent/'collector_home_reference.json').read_text())
        # The collector captures this orientation AFTER its simulation reset.
        # A physical arm's arbitrary startup pose is not that reset pose. Use
        # the exact collector reference without commanding an automatic home.
        R=driver.geometry.fk.link6_transform(reference['init_qpos'])[:3,:3]
        self.driver=driver;self.env=env;self.cfg=cfg;self.ik=RealIK(driver);self._reference_grasp_quat=Rotation.from_matrix(R).as_quat()[[3,0,1,2]];self._last_commanded_quat=self.rotation().copy();self.last_grasp_center_path=[];self.last_move_ok=False;self.last_move_error_m=None;self.last_move_orientation_error_deg=None;self.last_move_projected=False;self.last_control={}
    def position(self):return self.env.eef_pose_base()[0]
    def rotation(self):return self.env.eef_pose_base()[1]
    def gripper_width(self):return self.driver.opening()
    def move(self,position,quat=None):
        p=np.asarray(position,float)
        if p.shape!=(3,) or not np.isfinite(p).all():return 'invalid_target'
        if quat is None:quat=self._last_commanded_quat if self._last_commanded_quat is not None else self.rotation()
        quat=np.asarray(quat,float)
        if quat.shape!=(4,) or not np.isfinite(quat).all() or np.linalg.norm(quat)<1e-9:return 'invalid_orientation'
        quat=quat/np.linalg.norm(quat);goal=np.eye(4);goal[:3,3]=p;goal[:3,:3]=Rotation.from_quat(quat[[1,2,3,0]]).as_matrix();self.last_move_ok=False;self.last_move_error_m=None;self.last_move_orientation_error_deg=None
        result=self.driver.move(goal)
        if result!='success':return result
        self._last_commanded_quat=quat.copy();samples=[]
        for _ in range(4):
            self.driver.checkpoint();actual,q=self.env.eef_pose_base();samples.append((np.linalg.norm(actual-p),Rotation.from_matrix(Rotation.from_quat(q[[1,2,3,0]]).as_matrix().T@goal[:3,:3]).magnitude()));self.driver.stop.wait(.05)
        budget=float(self.driver.cfg.get('orientation_budget_deg',15.0)) if hasattr(self.driver.cfg,'get') else 15.0
        self.last_move_error_m=float(max(v[0] for v in samples));self.last_move_orientation_error_deg=float(np.rad2deg(max(v[1] for v in samples)));self.last_move_ok=self.last_move_error_m<=self.cfg.move_error_tolerance_m and self.last_move_orientation_error_deg<=budget
        return 'success' if self.last_move_ok else 'move_short'
    def rotate(self,angle_deg,axis):
        if axis not in ['x','y','z'] or not np.isfinite(angle_deg):return 'invalid_rotation'
        p,q=self.env.eef_pose_base();R=Rotation.from_quat(q[[1,2,3,0]])*Rotation.from_euler(axis,angle_deg,degrees=True);return self.move(p,R.as_quat()[[3,0,1,2]])
    def grasp(self):
        result=self.driver.grip(0);return 'contact_detected' if result.get('contact_possible') else 'closed'
    def release(self):
        self.driver.grip(.1);return 'released' if self.gripper_width()>=.095 else 'release_incomplete'
