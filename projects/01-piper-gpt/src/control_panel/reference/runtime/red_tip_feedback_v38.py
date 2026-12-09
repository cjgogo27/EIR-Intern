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
  if v[5]['task_key']!='red_objects_in_basket':return tuple(v)
  previous=v[1]['grasp']
  def grasp(target_name:str)->str:
   """Grasp a visually separated tomato or can at its visible center using CAD fingertip contact and footprint PCA yaw. Closure alone is unconfirmed; explicitly lift and observe following."""
   if not any(t in target_name.lower() for t in ('tomato','can')):return previous(target_name=target_name)
   m=pt._estimate(ctx,target_name);points=m['points'];high=m['high'][2]
   ext=m['high']-m['low']
   if max(ext)>(.12 if 'can' in target_name.lower() else .06):raise RuntimeError('Target segmentation merges objects; no motion executed')
   contact=m['center'].copy();contact,perturbed=_branch_grasp_target(ctx,contact)
   reference=np.asarray(ctx.arm._reference_grasp_quat)
   if min(ext[:2])/max(max(ext[:2]),1e-6)<.75:
    xy=points[:,:2];_,_,vt=np.linalg.svd(xy-xy.mean(0),full_matrices=False);minor=vt[1];r=Rotation.from_quat(reference[[1,2,3,0]]);jaw=r.as_matrix()[:2,1];delta=np.arctan2(minor[1],minor[0])-np.arctan2(jaw[1],jaw[0]);delta=(delta+np.pi/2)%np.pi-np.pi/2;reference=(Rotation.from_rotvec([0,0,delta])*r).as_quat()[[3,0,1,2]]
   from visible_approach_v38 import select
   reference=select(ctx,target_name,contact,reference)
   rotation=Rotation.from_quat(reference[[1,2,3,0]])
   goal=contact-rotation.apply([0,0,OFFSET]);approach=goal.copy();approach[2]=max(.145,high+.06);pt._path(ctx,approach,reference);iterations=[]
   from contact_path_v33 import move_tip
   error=move_tip(ctx,contact,reference)
   if error>.005:raise RuntimeError('Fingertip contact target not reached')
   ctx.grasp_perturbation_applied=perturbed
   value=ctx.arm.grasp();pt._invalidate(ctx);feedback=json.loads(_grasp_feedback(ctx,value));pad=pt._pad(ctx);pad[2]+=ctx.model_z_offset;lift=pad.copy();lift[2]+=max(.06,float(ext[2])+.02);feedback.update(grasp_center=pad.tolist(),suggested_clearance_lift=lift.tolist(),clearance_margin_m=.02,contact_mode='CAD fingertip',tip_offset_from_middle_pad_m=OFFSET,contact_tracking_error_m=error,visible_approach=ctx._last_visible_grasp_clearance);return json.dumps(feedback)
  v[1]['grasp']=grasp;v[3]=tools_to_prompt(v[1]);v[4]=build_tools_schema(v[1]);v[2]+='\nThe tomato/can grasp skill uses the CAD fingertip contact region, preserving the same 65.5mm TCP. To lift, use move with motion_mode="grasp_center_radial" and a target above the last measured finger-pad center. Verify object following and sufficient height. A rejected merged target mask is not evidence of a held object. After a failed move, plan from returned actual pose, never from the requested endpoint.';v[5]['tip_grasp_revision']='red-tip-visible-neighbor-approach-v38';return tuple(v)
 rollout.configure_context=configured
