"""Drawer observation path exits sideways before crossing the cabinet's depth."""
import json
def install():
 from guava.tools import piper_tools as pt
 previous=pt.home_pose
 def home_pose(ctx):
  if ctx.env.cfg.task!='close_drawer':return previous(ctx)
  if ctx.arm.gripper_width()<.06:return json.dumps({'home':'refused','reason':'Open an empty gripper before observation.'})
  pt._invalidate(ctx);p=pt._pad(ctx).copy()
  # Same declared x=0.20 outside staging corridor used by the drawer pusher.
  # Keep current height and Y until clear of the cabinet, then use original views.
  if float(p[0])>.20:
   p[0]=.20;pt._path(ctx,p)
  return previous(ctx)
 pt.home_pose=home_pose
