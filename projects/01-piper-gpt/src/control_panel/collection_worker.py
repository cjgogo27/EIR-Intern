"""One opt-in real session in a fresh process; web startup never imports it."""
import argparse,contextlib,json,os,pathlib,sys,time,threading,traceback,types

def emit(kind,data):
    print(json.dumps({'event':kind,'data':data},ensure_ascii=False),flush=True)

def setup_paths(deployment):
    from integrity import validate_deployment
    validate_deployment(deployment)
    cfg=json.loads(pathlib.Path(deployment['config_path']).read_text());cal=json.loads(pathlib.Path(deployment['calibration_path']).read_text());sys.path[:0]=[deployment['runtime_root'],cfg['legacy_vendor_root'],cfg['preparation_root'],cfg['astra_transport_root']]
    from profile import validate_profile
    validate_profile(cfg,cal)
    from geometry import Geometry
    from real_deploy.lib.piper_kinematics import PiperGeometry
    geometry=Geometry(PiperGeometry(pathlib.Path(cfg['urdf_path'])),cfg['joint_limits_rad'],cfg['tcp_offset_m'],cfg['tip_offset_m'],json.loads(pathlib.Path(cfg['body_bounds_path']).read_text())['bounds_mm'],cal['T_link6_wrist'])
    return cfg,cal,geometry

@contextlib.contextmanager
def station(deployment,output,stop,prepare=False):
    import fcntl
    cfg,cal,g=setup_paths(deployment);base=pathlib.Path(cfg['preparation_root']);pause=base/'REAL_EXECUTION_PAUSED';lock=open(cfg['can_lock_path'],'a+');camera_lock=None;camera=None;service=None;cleared=False;robot=None
    try:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('另一个版本正在使用机械臂；不能并行控制同一台真机。')
        if stop.is_set() or (output/'STOP').exists():raise RuntimeError('用户已停止')
        from io_adapter import make_robot
        robot=make_robot(cfg,output);time.sleep(.6);s=robot.read_state(wait_s=.3)
        if prepare:
            # This branch is available only through the separately confirmed
            # support/empty-gripper UI button. It never starts a policy task.
            from supported_handoff import handoff
            from real_deploy.lib.safety import JOINT_RAD_TO_SDK
            (output/'controller_initial_state.json').write_text(json.dumps(s.as_dict(),ensure_ascii=False,indent=2));robot.guard.check_joint_limits(s.joints_rad,robot.cfg);g.check_joints(s.joints_rad)
            records=[]
            def record(kind,data):
                records.append({'type':kind,'data':data,'at_unix':time.time()})
                (output/'controller_preparation.json').write_text(json.dumps(records,ensure_ascii=False,indent=2))
                if (output/'STOP').exists():raise RuntimeError('用户已停止设备准备，请保持支撑。')
            if s.enabled and s.ctrl_mode==1 and s.motion_status==1 and not s.arm_status and not s.err_code:
                from motion_adapter import supported_stationary_hold
                final=supported_stationary_hold(robot,g,cal,record,stopped=lambda:stop.is_set() or (output/'STOP').exists())
            else:final=handoff(robot,JOINT_RAD_TO_SDK,True,record)
            yield {'controller':final.as_dict()},None,None,None;return
        if not s.enabled or s.ctrl_mode!=1:
            raise RuntimeError('机械臂尚未处于已使能的 CAN 位置控制。先使用界面“设备准备”；该操作需现场可靠支撑空爪机械臂。')
        if s.arm_status or s.err_code:raise RuntimeError('控制器状态异常；停止并处理现场设备后重试。')
        if s.motion_status:raise RuntimeError('控制器仍报告未到位。先使用界面“设备准备”核验静止并恢复真实到位；需空爪、现场可靠支撑。不会自动清除状态或开始任务。')
        robot.wait_for_stable_idle()
        from home_pose import return_to_begin
        home_report=return_to_begin(robot,g,cal,output,lambda:stop.is_set() or (output/'STOP').exists())
        (output/'home_return.json').write_text(json.dumps(home_report,ensure_ascii=False,indent=2))
        camera_lock=open(base/'runs/camera_exclusive.lock','a+')
        try:fcntl.flock(camera_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('另一个界面或任务正在使用相机；请先关闭它的预览。')
        from perception_service import PerceptionService
        service=PerceptionService(deployment.get('perception_service'),cfg['sam_url'],output,stop);service.open()
        from camera import Camera
        camera=Camera(cfg,output/'camera_raw');camera.open()
        if stop.is_set() or (output/'STOP').exists():raise RuntimeError('用户已停止')
        if pause.exists():pause.unlink()
        cleared=True
        yield cfg,cal,g,(robot,camera)
    finally:
        try:
            if cleared and not pause.exists():pause.write_text(json.dumps({'reason':'Collection UI task ended; never auto-resume','at_unix':time.time()}))
            # 任务结束/失败后回到停靠位（高、远离桌面）；尽力而为，不影响错误上报。
            try:
                from home_pose import return_to_rest
                (output/'rest_return.json').write_text(json.dumps(return_to_rest(robot,g,cal,output),ensure_ascii=False,indent=2),encoding='utf8')
            except Exception as exc:
                (output/'rest_return.json').write_text(json.dumps({'result':'rest_failed','error':str(exc)},ensure_ascii=False),encoding='utf8')
        finally:
            try:
                if camera:camera.close()
            finally:
                try:
                    if service:service.close()
                finally:
                    if camera_lock:camera_lock.close()
                    try:
                        if robot and hasattr(robot._sdk,'DisconnectPort'):robot._sdk.DisconnectPort()
                    finally:lock.close()

def run(deployment,task,output,stop,event=emit,fixture_driver=None,fixture_provider=None,fixture_registry=None):
    from collection_source import prepare,install_patches
    from real_io import RealDriver,RealEnv,RealArm,capture_robot_boxes,filter_points,finger_hulls
    from faults import HardwareFault,StopRequested
    reference=deployment['collection_reference_root'];os.environ['GUAVA_ROBOT']='Piper';os.environ['GUAVA_PIPER_TOOLS']='1'
    rollout,tools,initial=prepare(reference,lambda ctx:ctx.driver.capture(ctx),capture_robot_boxes,filter_points,finger_hulls)
    from guava.config import CollectionConfig
    profiles=json.loads((pathlib.Path(__file__).parent/'task_profiles.json').read_text());profile=profiles[task['id']];raw=profile['config'];cfg=CollectionConfig();cfg.task_name=task['instruction'];cfg.sim.task=profile['source_task'];cfg.turn_budget=raw['turn_budget'];cfg.max_retries=raw['max_retries'];cfg.llm.max_tokens=raw['llm']['max_tokens'];cfg.llm.model='gpt-6-astra';cfg.llm.base_url=deployment['api_base_url'];cfg.output_dir=str(output);cfg.sim.perception='sam3';cfg.sim.grasp='pca';cfg.sim.motion_speed=raw['sim']['motion_speed'];cfg.sim.object_aliases=raw['sim'].get('object_aliases',{});cfg.robot.gripper_max_width_m=.1
    if task['id']=='pick_up_orange':cfg.sim.object_aliases={'orange':'orange'}
    install_patches(reference,output,cfg.sim.task)
    messages=[];driver=None;result=None;ctx=None
    try:
        context=station(deployment,output,stop) if fixture_driver is None else contextlib.nullcontext((fixture_driver.cfg,fixture_driver.cal,fixture_driver.geometry,(None,None)))
        with context as (station_cfg,cal,g,devices):
            if fixture_driver is None:driver=RealDriver(*devices,g,station_cfg,cal,output,stop,event)
            else:driver=fixture_driver
            from execution_policy import summary
            execution_policy=summary(station_cfg);(output/'execution_policy.json').write_text(json.dumps(execution_policy,ensure_ascii=False,indent=2));event('execution_policy',{'message':execution_policy['description']})
            cfg.robot.ik_backend='real_piper_guarded_fk';cfg.robot.sam3_url=station_cfg['sam_url'];cfg.sim.camera.name='robot0_real_top';cfg.sim.camera.width=640;cfg.sim.camera.height=480;cfg.sim.camera_views=['robot0_real_top']
            driver.tools=tools;env=RealEnv(driver,cfg);driver.environment=env;arm=RealArm(driver,env,cfg.robot)
            from guava.perception.sam3 import SAM3Solver
            perception=SAM3Solver(station_cfg['sam_url']);bootstrap=tools.ToolContext(env,arm,perception);bootstrap.driver=driver;driver.ctx=bootstrap;driver.capture(bootstrap);driver.set_table_region(bootstrap)
            # configure_context is the verified collection code plus the same
            # collector overlays. The driver reference is an IO-only attribute.
            context_class=tools.ToolContext
            def context_factory(*a,**k):
                ctx=context_class(*a,**k);ctx.driver=driver;return ctx
            tools.ToolContext=context_factory
            ctx,registry,system,text,schema,runtime=rollout.configure_context(env,arm,perception,cfg)
            if fixture_registry is not None:registry=fixture_registry(registry)
            driver.ctx=ctx;driver.capture(ctx);messages=initial(cfg.task_name,tools._encode(ctx.last_rgb),text,tools._gripper_state_text(ctx));messages[0]['content']=system
            runtime.update(mode='real_collection_piper',coordinate_frame='table_aligned',source_mapping=profile['source_mapping_note'],hardware_geometry='real FK and unchanged historical calibration; physical jaw range100mm',real_result_review='independent/not simulator reward',simulator_reset=False,simulator_checkpoint_restore=False)
            (output/'effective_protocol.json').write_text(json.dumps({'task_id':task['id'],'source_task':cfg.sim.task,'turn_budget':cfg.turn_budget,'max_retries':cfg.max_retries,'max_tokens':cfg.llm.max_tokens,'system_prompt':system,'tools_schema':schema,'runtime_metadata':runtime},ensure_ascii=False,indent=2))
            from collection_provider import make_provider
            provider=fixture_provider or make_provider(cfg,output,stop,event,driver)
            original=rollout.execute_observe;attempts=[]
            def audited(ctx,registry,name,args):
                item={'name':name,'arguments':args,'ok':None};attempts.append(item)
                try:
                    answer=original(ctx,registry,name,args);item.update(result=answer[0],ok=answer[1]);event('tool_result',{'name':name,'arguments':args,'result':answer[0],'ok':answer[1],'physical_execution':driver.physical_execution});return answer
                except BaseException as exc:item.update(ok=False,error_type=type(exc).__name__,error=str(exc));raise
                finally:
                    item['physical_execution']=driver.physical_execution;(output/'actions.json').write_text(json.dumps(attempts,ensure_ascii=False,indent=2))
            rollout.execute_observe=audited
            trajectory=rollout.continue_rollout(ctx,registry,provider,cfg,0,messages,runtime,tools_text=text,tools_schema=schema,save_checkpoints=False)
            event('model_terminal',{'terminal':trajectory.quality['terminal'],'physical_execution':driver.physical_execution,'verified_success':None})
            result={'outcome':trajectory.quality['end_reason'],'terminal':trajectory.quality['terminal'],'verified_success':None,'action_count':trajectory.quality['action_count'],'physical_execution':driver.physical_execution,'decision_source':'gpt_api','pipeline':'original_collection_loop_real_io','quality':trajectory.quality,'finished_unix':time.time()}
            return result
    except StopRequested as exc:result={'outcome':'stopped','message':str(exc),'verified_success':None,'physical_execution':bool(driver and driver.physical_execution)};raise
    except HardwareFault as exc:result={'outcome':'hardware_fault','message':str(exc),'verified_success':None,'physical_execution':bool(driver and driver.physical_execution)};raise
    finally:
        (output/'messages.json').write_text(json.dumps(messages,ensure_ascii=False,indent=2),encoding='utf8')
        if result is not None:(output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--deployment',required=True);parser.add_argument('--output',required=True);parser.add_argument('--task');parser.add_argument('--prepare-controller',action='store_true');args=parser.parse_args();deployment=json.loads(pathlib.Path(args.deployment).read_text());output=pathlib.Path(args.output);output.mkdir(parents=True,exist_ok=True);stop=threading.Event()
    owner=int(os.environ.get('GUAVA_PANEL_OWNER_PID','0'))
    if not owner or owner!=os.getppid():raise RuntimeError('真机 worker 只能由当前界面显式启动。')
    def monitor_owner():
        while not stop.wait(.25):
            if os.getppid()!=owner or (output/'STOP').exists():stop.set();return
    threading.Thread(target=monitor_owner,daemon=True).start()
    try:
        if args.prepare_controller:
            with station(deployment,output,stop,prepare=True) as (result,*_):pass
        else:result=run(deployment,json.loads(pathlib.Path(args.task).read_text()),output,stop)
        (output/'worker_result.json').write_text(json.dumps({'ok':True,'result':result},ensure_ascii=False));emit('finished',{'result':result})
    except BaseException as exc:
        result={'ok':False,'error':str(exc),'error_type':type(exc).__name__};(output/'worker_result.json').write_text(json.dumps(result,ensure_ascii=False));emit('error',{'message':str(exc),'error_type':type(exc).__name__});return 1
    return 0
if __name__=='__main__':sys.exit(main())
