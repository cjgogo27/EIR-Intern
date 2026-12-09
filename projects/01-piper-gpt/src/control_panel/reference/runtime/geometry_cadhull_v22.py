from pathlib import Path
from robosuite_piper import piper_gripper as g
old_path=g.piper_mjcf_path
candidate=Path(__file__).with_name('candidate_cadhull_v22.xml')
def install():
 g.piper_mjcf_path=lambda name: str(candidate) if name=='piper_gripper.xml' else old_path(name)
 old=g.PiperGripperBase._important_geoms.fget
 def important(self):
  d=old(self)
  for side,link in [('left','link7'),('right','link8')]:
   d[side+'_finger']=d[side+'_finger']+[link+'_tip_contact']
   d[side+'_fingerpad']=d[side+'_fingerpad']+[link+'_tip_contact']
  return d
 g.PiperGripperBase._important_geoms=property(important)
