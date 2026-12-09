"""CAD-defined fingertip grasp, preserving the original perturbation hook and feedback."""
import json,numpy as np
from scipy.spatial.transform import Rotation
OFFSET=.1358-.005011089-.09755

def install():
 from guava.collection import rollout
 from guava.tools import piper_tools as pt
 from guava.tools.tools import _branch_grasp_target,_grasp_feedback
 from guava.tools.schema import tools_to_prompt,build_tools_schema
 original=rollout.configure_context
 def configured(*args,**kwargs):
  v=list(original(*args,**kwargs));ctx=v[0]
  if v[5]['task_key']!='remove_cube_from_tray':return tuple(v)
  def grasp(target_name:str)->str:
   """Grasp an inverted cup's visible upper band or the visible small cube with calibrated finger-tip contact. Closure alone is unconfirmed; explicitly lift and observe following."""
   m=pt._estimate(ctx,target_name);points=m['points'];high=m['high'][2]
   if 'cup' in target_name.lower():
    if max(m['high'][:2]-m['low'][:2])>.12:raise RuntimeError('Merged or ambiguous cup mask; observe one distinct cup')
    band=points[points[:,2]>high-.015]
    if len(band)<10:raise RuntimeError('Upper cup band not visible')
    contact=np.r_[np.median(band[:,:2],axis=0),high-.01]
   else:
    if max(m['high']-m['low'])>.06:raise RuntimeError('Small cube segmentation is ambiguous; no motion executed')
    contact=m['center'].copy()
   contact,perturbed=_branch_grasp_target(ctx,contact)
   reference=ctx.arm._reference_grasp_quat;rotation=Rotation.from_quat(reference[[1,2,3,0]])
   goal=contact-rotation.apply([0,0,OFFSET]);approach=goal.copy();approach[2]=max(.145,high+.06);lift=pt._pad(ctx);lift[2]=max(float(lift[2]),float(approach[2]));pt._path(ctx,lift,reference);pt._path(ctx,approach,reference);iterations=[]
   for _ in range(4):
    p,q=ctx.env.eef_pose_base();rotation=Rotation.from_quat(q[[1,2,3,0]]);goal=contact-rotation.apply([0,0,OFFSET]);pt._path(ctx,goal,reference)
    p,q=ctx.env.eef_pose_base();tip=pt._pad(ctx)+Rotation.from_quat(q[[1,2,3,0]]).apply([0,0,OFFSET]);error=float(np.linalg.norm(tip-contact));iterations.append({'tip':tip.tolist(),'error':error})
    if error<=.003:break
   if error>.005:raise RuntimeError('Fingertip contact target not reached')
   ctx.grasp_perturbation_applied=perturbed
   value=ctx.arm.grasp();pt._invalidate(ctx);feedback=json.loads(_grasp_feedback(ctx,value));pad=pt._pad(ctx);pad[2]+=ctx.model_z_offset;lift=pad.copy();lift[2]+=float(m['high'][2]-m['low'][2])+.02;feedback.update(grasp_center=pad.tolist(),suggested_clearance_lift=lift.tolist(),clearance_margin_m=.02,contact_mode='CAD fingertip',tip_offset_from_middle_pad_m=OFFSET,contact_tracking_error_m=error);return json.dumps(feedback)
  v[1]['grasp']=grasp;v[3]=tools_to_prompt(v[1]);v[4]=build_tools_schema(v[1]);v[2]+='\nThe inverted-cup/small-cube grasp skill uses the CAD fingertip contact region, preserving the same 65.5mm TCP. To lift, use move with motion_mode="grasp_center_radial" and a target above the last measured finger-pad center. Verify object following and sufficient height. A rejected oversized cube mask is not evidence of a held cube.';v[5]['tip_grasp_revision']='CAD-tip-observed-lift-feedback-v4';return tuple(v)
 rollout.configure_context=configured
