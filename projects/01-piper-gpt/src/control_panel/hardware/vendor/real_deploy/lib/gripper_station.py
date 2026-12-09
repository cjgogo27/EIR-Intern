"""Environment adapter for the explicitly selected official 100 mm AGX gripper.

Uses the existing guard, arrival checks and contact reporting. The legacy
70 mm profile remains the default elsewhere. No controller limits are written.
"""
from dataclasses import replace
import math
import time
from real_deploy.lib.piper_io import PiperReal
from real_deploy.lib.safety import SafetyConfig

OFFICIAL_GRIPPER_MAX_M = .100

class Official100mmPiper(PiperReal):
    def __init__(self, **kwargs):
        if 'cfg' in kwargs:
            raise ValueError('Official gripper profile owns its range configuration')
        super().__init__(cfg=replace(SafetyConfig(), gripper_max_m=OFFICIAL_GRIPPER_MAX_M), **kwargs)

    def connect(self, *, wait_s=3.):
        super().connect(wait_s=wait_s)
        # Query only: profile selection never silently rewrites controller limits.
        sent=time.time()
        self._sdk.ArmParamEnquiryAndConfig(param_enquiry=4, param_setting=0,
            data_feedback_0x48x=0, end_load_param_setting_effective=0, set_end_load=3)
        time.sleep(.4)
        reply=self._sdk.GetGripperTeachingPendantParamFeedback()
        if reply.time_stamp<sent or reply.arm_gripper_teaching_param_feedback.max_range_config!=100:
            raise ValueError('Official100mm profile requires a fresh controller 100mm range reply')
        self._sdk.SetSDKGripperRangeParam(0., OFFICIAL_GRIPPER_MAX_M)
        self._log({'event':'station_gripper_profile_preflight', 'time':time.time(),
                   'controller_max_mm':100,'controller_reply_time':reply.time_stamp,
                   'controller_configuration_written':False,
                   'sdk_range_m':self._sdk.GetSDKGripperRangeParam()})

    def move_gripper(self, target_m, **kwargs):
        self.last_motion_sent = False
        self.guard.gate_gripper(float(target_m))
        before = self.read_state(require_enabled=True)
        if not 0 <= before.gripper_m <= self.cfg.gripper_max_m:
            raise ValueError('Gripper feedback outside selected hardware profile')
        # Keep the existing 70 mm maximum command step, with feedback headroom.
        count = max(1, math.ceil(abs(target_m-before.gripper_m) / .050))
        results = []
        try:
            for i in range(1, count+1):
                target = before.gripper_m+(target_m-before.gripper_m)*i/count
                result = super().move_gripper(target, **kwargs)
                results.append(result)
                if result.get('contact_possible'):
                    break
                self.wait_for_idle(timeout_s=2.)
        except Exception:
            self.last_motion_sent = self.last_motion_sent or any(r.get('command_sent') for r in results)
            raise
        return {**results[-1], 'requested_target_m': float(target_m),
                'station_profile': 'official_agx_100mm', 'segments': results}
