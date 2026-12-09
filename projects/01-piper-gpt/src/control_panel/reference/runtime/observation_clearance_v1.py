"""Isolated shell/red observation transit; 0.24m is a declared test clearance."""
import json,numpy as np
def install():
 from guava.tools import piper_tools as pt
 previous=pt.home_pose
 def home_pose(ctx):
  """Open empty gripper only. Raise and translate the pad center at 0.24m base-frame clearance for observation; no release or grasp confirmation is implied."""
  if ctx.env.cfg.task not in ('shell_game','red_objects_in_basket'):return previous(ctx)
  if ctx.arm.gripper_width()<.06:return json.dumps({'home':'refused','reason':'Open an empty gripper before observation.'})
  pt._invalidate(ctx);goal=pt._pad(ctx);goal[2]=max(float(goal[2]),.24);pt._path(ctx,goal)
  pt._path(ctx,[.20,0,.24]);first=pt._save_view(ctx)
  pt._path(ctx,[.20,.15,.24]);second=pt._save_view(ctx);ctx._piper_scan_views=[first,second]
  return json.dumps({'home':'success','observation_views':2,'clearance_base_z_m':.24,'source':'declared observation-path engineering clearance','motion':'recorded radial tilt selection'})
 pt.home_pose=home_pose
