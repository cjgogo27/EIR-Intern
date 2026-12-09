"""Evidence-backed observer/planner fixes; no hidden scene state or scoring access."""
import functools,json,numpy as np
from scipy.spatial.transform import Rotation

def install(out):
 from guava.collection import rollout
 from guava.tools import piper_tools as pt
 from guava.tools.tools import _encode
 original_configure=rollout.configure_context
 original_execute=rollout.execute_observe
 original_append=rollout.append_observation
 original_size=pt.get_position_and_size
 original_grasp=pt.grasp
 pending={}
 def projected_size(ctx,object_name:str)->str:
  value=json.loads(original_size(ctx,object_name));m=pt._estimate(ctx,object_name)
  # Calibrated camera transform + RGB-D estimate, not simulator object positions.
  if ctx.last_pose_mat is not None and ctx.last_K is not None:
   point=np.linalg.solve(ctx.last_pose_mat,np.r_[m['center'],1.])[:3]
   if point[2]>0:
    pix=ctx.last_K@point;value['image_center_px']=(pix[:2]/pix[2]).round(2).tolist()
    value['image_coordinates']='u increases toward image right, v downward; estimate from currently available RGB-D; occlusion can bias center'
  return json.dumps(value)
 projected_size.__name__='get_position_and_size'
 pt.get_position_and_size=projected_size
 def configured(env,arm,perception,cfg,grasp_planner=None):
  values=list(original_configure(env,arm,perception,cfg,grasp_planner));ctx=values[0]
  ctx._quality_task=cfg.sim.task
  if cfg.sim.task=='red_objects_in_basket':
   ref=Rotation.from_quat(arm._reference_grasp_quat[[1,2,3,0]])
   arm._reference_grasp_quat=(Rotation.from_rotvec([0,0,-np.pi/2])*ref).as_quat()[[3,0,1,2]]
   values[5]['grasp_reference_yaw_delta_deg']=-90
  if cfg.sim.task in ('apple_juice_order','red_objects_in_basket'):
   # Original exporter remains <=30 actions; allow explicit terminal turn.
   values[2]+='\nOBSERVATION UPDATE: After home_pose, two REAL images from the same fixed external camera are supplied, with the robot moved to different observation poses. Compare BOTH for occluded objects; they are observations of one scene, not separate scenes. The last image matches the reported current gripper state. Stored views become stale after moving objects. get_position_and_size also provides a calibrated image_center_px [u,v] estimate: u increases to the RIGHT of the image. Robot-frame x alone does NOT encode image left/right. Before declaring completion, clear occlusion with an empty open gripper, reobserve, and verify every task object. If an object remains hidden, completion is unconfirmed.'
   if cfg.sim.task=='apple_juice_order':
    values[2]+='\nFor this sorting task, left-to-right means the supplied camera image: the smaller apple should be visually LEFT of the juice bottle. Compare both current image positions (apple u < bottle u); do not infer ordering from robot-frame x alone. Use camera-relative align(left/right) to select the correct side, then place gently with clearance from the other object. Transport above the other object before descending; do not sweep a held apple into the bottle.'
   else:
    values[2]+='\nFor all-red-object collection, inspect the whole scene and both observation views before and after placing objects. Available descriptive labels include tomato, can, potato, pear and basket; identify which are red from the images. Moving one red item is not evidence that all red items were collected. Use fresh visual queries for suspected occluded items instead of treating not currently visible as absent. A failed grasp descent has NOT closed the fingers and is not a confirmed grasp. Avoid retrying the same obstructed descent unchanged.'
  if cfg.sim.task in ('apple_juice_order','red_objects_in_basket'):
   import viser.transforms as vtf
   base=env.base_wxyz_xyz();R=vtf.SO3(wxyz=base[:4]).as_matrix();offset=np.asarray(env.rob.table_offset);half=np.asarray(env.rob.table_full_size[:2])/2
   corners=[]
   for dx,dy in [(-1,-1),(-1,1),(1,1),(1,-1)]:
    corner=R.T@(offset+np.r_[half*[dx,dy],0]-np.asarray(base[4:]));corners.append(corner[:2].tolist())
   bounds=np.asarray(corners)
   values[2]+='\nKnown installation geometry (not object state): tabletop polygon XY in the same command frame is '+json.dumps(corners)+'. Keep the FULL object footprint on the board when placing beside another object. The TCP can reach past an edge but that is not a valid table placement. If the requested camera-left side lies off the board, move the other object camera-right within the board instead. Leave clearance from the other object during lateral transport; lower only after completing lateral motion.'
   values[5]['installation_table_polygon_xy']=corners
  values[5]['task_quality_revision']='quality_v4_multiview_board_retry'
  return tuple(values)
 def execute(ctx,registry,name,args):
  value=original_execute(ctx,registry,name,args)
  if name=='home_pose' and ctx._quality_task in ('apple_juice_order','red_objects_in_basket'):
   try:ok=json.loads(value[0]).get('home')=='success'
   except Exception:ok=False
   views=getattr(ctx,'_piper_scan_views',[])
   if ok and len(views)>=2:pending['images']=[_encode(view[0]) for view in views]
  return value
 def append(messages,text,image,gripper):
  imgs=pending.pop('images',None)
  if imgs:
   content=[{'type':'image_url','image_url':{'url':'data:image/png;base64,'+im}} for im in imgs]
   content.append({'type':'text','text':text+'\nTwo sequential real observation views: image 1 earlier arm pose, image 2 current arm pose. Objects were not intentionally moved.\n'+(gripper or '')})
   messages.append({'role':'user','content':content})
  else:original_append(messages,text,image,gripper)
 rollout.configure_context=configured;rollout.execute_observe=execute;rollout.append_observation=append
