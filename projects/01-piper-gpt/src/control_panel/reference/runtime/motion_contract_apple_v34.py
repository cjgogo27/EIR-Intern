"""Explicit opt-in grasp-center/radial mode; default move semantics remain exact TCP."""
import functools,json,numpy as np

def install():
 from guava.collection import rollout
 from guava.tools import piper_tools as pt
 from guava.tools.schema import tools_to_prompt,build_tools_schema
 original=rollout.configure_context
 def configured(*args,**kwargs):
  v=list(original(*args,**kwargs));ctx=v[0]
  if v[5]['task_key'] not in ('close_drawer','shell_game','red_objects_in_basket','apple_juice_order'):return tuple(v)
  previous=v[1]['move']
  def move(target_position:list[float],motion_mode:str='preserve_tcp')->str:
   """Move in tabletop-aligned metres. preserve_tcp (default) keeps orientation and targets displayed TCP. grasp_center_radial explicitly targets the center between finger pads and permits recorded radial tilt to reach; use for staged drawer pushing or lifting. Inspect returned actual pose; no grasp is confirmed by motion."""
   if motion_mode=='preserve_tcp':return previous(target_position=target_position)
   if motion_mode!='grasp_center_radial':raise ValueError('Unknown motion_mode')
   goal=np.asarray(target_position,dtype=float)
   if goal.shape!=(3,) or not np.isfinite(goal).all():raise ValueError('Three finite coordinates required')
   goal=goal.copy();goal[2]-=ctx.model_z_offset;pt._invalidate(ctx)
   try:status=pt._path(ctx,goal)
   except RuntimeError as exc:status=str(exc)
   actual=pt._pad(ctx);error=float(np.linalg.norm(actual-goal));actual[2]+=ctx.model_z_offset
   return json.dumps({'motion_mode':motion_mode,'motion':status,'landed':status=='success' and error<=.005,'grasp_center':actual.tolist(),'error_m':error,'declared_radial_tilt_degrees':[p.get('radial_tilt_deg') for p in ctx.arm.last_grasp_center_path],'grasp_confirmed':False})
  v[1]['move']=move;v[3]=tools_to_prompt(v[1]);v[4]=build_tools_schema(v[1])
  v[2]+='\nmove has an explicit optional motion_mode. Default preserve_tcp retains the original TCP/orientation contract. motion_mode="grasp_center_radial" targets the finger-pad center and explicitly allows radial tilt; do not use TCP coordinates for that mode. The returned grasp_center is the actual center in the same observation coordinate frame. Select mode explicitly in the recorded tool call. All movement remains physical and failures stop the sequence.'
  if v[5]['task_key']=='close_drawer':
   v[2]+='\nFor this tall drawer, use move with motion_mode="grasp_center_radial". With empty closed fingers and observed compact handle center h and inward direction d, stage first at [0.20, h_y-0.065*d_y, h_z], then [h_x,h_y-0.065*d_y,h_z]. Next approach to h-0.031*d; push along d in small observed steps up to 0.10m. Retract outward before home_pose. These are declared pusher clearance distances, never hidden object coordinates. Never continue from an assumed position after landed=false.'
  v[5]['motion_contract_revision']='explicit_grasp_center_radial_red_v25';return tuple(v)
 rollout.configure_context=configured
