"""Thin wrapper over the unchanged, pinned guarded Piper IO implementation."""
import pathlib,json,time,math
from dataclasses import replace
from real_deploy.lib.piper_io import PiperReal
from real_deploy.lib.safety import SafetyConfig,JOINT_RAD_TO_SDK
from piper_sdk import C_PiperInterface_V2
from geometry import Rejected

def make_robot(config,output):
    # 100 mm 手爪：单步行程上限也必须放到 100 mm，否则无法一次全开（旧值 70 mm 是 70 mm 手爪的）。
    robot=PiperReal(can_name=config['can_interface'],cfg=replace(SafetyConfig(),gripper_max_m=.1,max_gripper_delta_m=.1),log_path=pathlib.Path(output)/'controller.jsonl',sdk_factory=lambda name:C_PiperInterface_V2(name,start_sdk_joint_limit=False,start_sdk_gripper_limit=False))
    from motion_adapter import PhysicalRotationGuard
    from execution_policy import policy
    robot.guard=PhysicalRotationGuard(robot.cfg,workspace_blocking=policy(config)['fixed_workspace_blocking'])
    robot.connect()
    robot._sdk.SearchPiperFirmwareVersion();time.sleep(.5)
    if robot._sdk.GetPiperFirmwareVersion()!='S-V1.8-2':raise Rejected('Firmware differs from the verified S-V1.8-2 motion backend')
    sent=time.time();robot._sdk.ArmParamEnquiryAndConfig(param_enquiry=4,param_setting=0,data_feedback_0x48x=0,end_load_param_setting_effective=0,set_end_load=3);time.sleep(.4);reply=robot._sdk.GetGripperTeachingPendantParamFeedback()
    if reply.time_stamp<sent or reply.arm_gripper_teaching_param_feedback.max_range_config!=100:raise Rejected('Fresh100mm controller range reply required')
    robot._sdk.SetSDKGripperRangeParam(0.,.1)
    return robot

def startup_hold(robot,geometry,config,calibration):
    state=robot.read_state().as_dict();q=geometry.check_joints(state['joints_rad'])
    if state['arm_status'] or state['err_code'] or state['motion_status']!=0:raise Rejected('Controller not healthy and idle at startup')
    geometry.check_path(q,[],calibration['T_base_table'],uncertainty_m=calibration['position_uncertainty_m'])
    if state['enabled'] and state['ctrl_mode']==1:return robot.wait_for_stable_idle()
    if state['enabled']:raise Rejected('Enabled arm controlled by another mode; operator must relinquish control')
    raw=[round(v*JOINT_RAD_TO_SDK) for v in q];started=time.monotonic();samples=[]
    # Load the checked CURRENT pose while disabled, then maintain the same target.
    robot._sdk.MotionCtrl_2(1,1,2,0);robot._sdk.JointCtrl(*raw)
    while time.monotonic()-started<3:
        robot._sdk.EnableArm(7);robot._sdk.JointCtrl(*raw);time.sleep(.02);s=robot.read_state(wait_s=.3);samples.append(s.as_dict())
        if max(abs(a-b) for a,b in zip(s.joints_rad,q))>math.radians(.8):raise Rejected('Startup hold changed measured pose')
        if s.arm_status or s.err_code:raise Rejected('Controller error during startup hold')
        if s.enabled and s.ctrl_mode==1 and s.motion_status==0:
            robot._log({'event':'checked_startup_hold','before':state,'samples':samples,'target_equals_checked_current_pose':True});return robot.wait_for_stable_idle()
    raise Rejected('Startup hold did not reach healthy enabled idle')
