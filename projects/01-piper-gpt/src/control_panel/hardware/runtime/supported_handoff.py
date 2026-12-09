"""Supported legacy-firmware handoff; the sole target is fresh measured pose."""
import time,math
class HandoffRejected(RuntimeError):pass

def checked_snapshot(robot,initial=None):
    s=robot.read_state(wait_s=.2)
    if s.arm_status or s.err_code or s.motion_status!=0:raise HandoffRejected('Controller is not healthy idle')
    if time.time()-s.timestamp>.15:raise HandoffRejected('Stale feedback during handoff')
    robot.guard.check_joint_limits(s.joints_rad,robot.cfg)
    if initial is not None and max(abs(a-b) for a,b in zip(initial,s.joints_rad))>math.radians(.8):raise HandoffRejected('Supported pose shifted; no new target is permitted')
    robot.guard.gate_joint_move(s.joints_rad,s.joints_rad)
    return s

def handoff(robot,raw_factor,operator_support_confirmed,record):
    if not operator_support_confirmed:raise HandoffRejected('Physical support is required')
    time.sleep(.6) # Allow all motor-enable feedback packets to arrive after ConnectPort.
    before=checked_snapshot(robot);record('before',before.as_dict());reference=list(before.joints_rad)
    if before.ctrl_mode==2:
        time.sleep(.2);checked_snapshot(robot,reference)
    if before.ctrl_mode==1 and before.enabled:
        robot.wait_for_stable_idle();return robot.read_state(require_enabled=True)
    if before.ctrl_mode not in [0,2]:raise HandoffRejected('Unexpected controller mode')
    if before.ctrl_mode==2:
        robot._sdk.MotionCtrl_1(0,0,2);record('end_teaching_sent',{})
        time.sleep(.1);checked_snapshot(robot,reference)
        robot._sdk.MotionCtrl_1(2,0,0);record('supported_controller_resume_sent',{})
        deadline=time.monotonic()+2
        while True:
            s=robot.read_state(wait_s=.2);record('reset_transition_feedback',s.as_dict())
            # Observe reset transitions without accepting them as an executable
            # state. No enable/target can be sent until healthy standby is seen.
            if (s.ctrl_mode==0 and not s.enabled and s.arm_status==0 and s.err_code==0 and s.motion_status==0):
                checked_snapshot(robot,reference);break
            if time.monotonic()>deadline:raise HandoffRejected('Reset did not enter disabled standby')
            time.sleep(.02)
    # Disabled startup uses the latest measured pose, never an earlier hand-held
    # reference. Reset/teaching transitions retain their stricter drift check.
    s=checked_snapshot(robot,reference if before.ctrl_mode==2 else None)
    if s.enabled:raise HandoffRejected('Expected disabled standby before preloading hold')
    if hasattr(s,'ee_xyz_mm'):
        robot.guard.gate_ee_move(s.ee_xyz_mm,s.ee_xyz_mm,s.ee_rpy_deg,s.ee_rpy_deg)
    target=list(s.joints_rad);raw=[round(q*raw_factor) for q in target]
    robot.guard.gate_joint_move(target,target)
    robot._sdk.MotionCtrl_2(1,1,2,0);robot._sdk.JointCtrl(*raw);record('preloaded_current_pose',{'target_rad':target})
    deadline=time.monotonic()+3
    while time.monotonic()<deadline:
        robot._sdk.EnableArm(7);robot._sdk.MotionCtrl_2(1,1,2,0);robot._sdk.JointCtrl(*raw);time.sleep(.02)
        s=checked_snapshot(robot,target);record('holding_feedback',s.as_dict())
        if s.enabled and s.ctrl_mode==1:
            robot.wait_for_stable_idle(target_rad=target);final=robot.read_state(require_enabled=True);record('CAN_hold_confirmed',final.as_dict());return final
    raise HandoffRejected('Enable/hold did not complete; operator must keep support')
