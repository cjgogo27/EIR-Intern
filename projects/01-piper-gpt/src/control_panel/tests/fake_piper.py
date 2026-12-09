"""Virtual controller: moving during target streaming, idle only after silence."""
import time,types,numpy as np
from scipy.spatial.transform import Rotation
from real_deploy.lib.safety import State
from real_deploy.lib.piper_io import PiperReal
from motion_adapter import PhysicalRotationGuard
class Clock:
    def __init__(self):self.now=1800000000.
    def time(self):return self.now
    def monotonic(self):return self.now
    def sleep(self,seconds):self.now+=max(seconds,.000001)
class Robot:
    def __init__(self,geometry,clock):
        self.g=geometry;self.clock=clock;self.q=np.array([.035151,.398668,-.405108,-.06737,.661864,-.018099]);self.guard=PhysicalRotationGuard();self.commands=[];self.fail=False;self.last_send=-1e30;self.last_motion_sent=False;self.motion_inhibited_reason=None;self.logs=[];self.force_busy=False;self.enable=True
        def joint(*values):
            self.commands.append(values);self.last_motion_sent=True
            if self.fail:raise RuntimeError('fixture controller fault')
            self.q=np.array(values)*np.pi/180000;self.last_send=self.clock.monotonic()
        self._sdk=types.SimpleNamespace(GetPiperFirmwareVersion=lambda:'S-V1.8-2',JointCtrl=joint,MotionCtrl_2=lambda *a:None,MotionCtrl_1=lambda *a:None)
    def read_state(self,**kwargs):
        T=self.g.fk.link6_transform(self.q);busy=self.force_busy or self.clock.monotonic()-self.last_send<.04
        return State(self.q.tolist(),.1,(T[:3,3]*1000).tolist(),Rotation.from_matrix(T[:3,:3]).as_euler('xyz',degrees=True).tolist(),self.enable,1,0,int(busy),0,self.clock.time())
    def _log(self,row):self.logs.append(row)
    _settled_nonarrival=staticmethod(PiperReal._settled_nonarrival)
