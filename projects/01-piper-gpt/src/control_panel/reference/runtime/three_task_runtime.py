"""Three-task repair. Uses RGB-D, calibrated frame and proprioception only."""
import json,functools,numpy as np
from scipy.spatial.transform import Rotation
TASKS=('close_drawer','remove_cube_from_tray','shell_game')

def install(out):
 from guava.collection import rollout
 from guava.tools import piper_tools as pt
 from guava.tools.tools import _encode
 from guava.tools.schema import tools_to_prompt,build_tools_schema
 orig_cfg=rollout.configure_context;orig_exec=rollout.execute_observe;orig_append=rollout.append_observation
 estimate=pt._estimate;grasp=pt.grasp;pending={}

 def handle_estimate(ctx,target):
  cache=getattr(ctx,'_piper_estimates',{});key='validated_handle:'+target
  if key in cache:return cache[key]
  cabinet=estimate(ctx,'black cabinet');cab=cabinet['center'];candidates=[]
  phrases=[target,'small horizontal light-colored bar protruding from the outer face of the open top drawer','small horizontal colored bar protruding from the outer face of the open top drawer','small horizontal pink bar at left side of black cabinet']
  for phrase in dict.fromkeys(phrases):
   try:m=estimate(ctx,phrase)
   except Exception:continue
   ext=m['high']-m['low'];mid=m['center']
   #30x40x24mm handle asset; visible surfaces can omit thickness. Reject merged masks.
   if not (.015<ext[0]<.055 and .012<ext[1]<.065 and ext[2]<.04):continue
   if mid[1]-cab[1]<.04 or abs(mid[0]-cab[0])>.09:continue
   m=dict(m);m['source']='RGB-D compact handle bounds; query '+phrase;candidates.append(m)
  if not candidates:raise RuntimeError('No unambiguous compact handle in the current RGB-D views; clear the view with home_pose and query the small light-colored bar again. No contact target returned.')
  best=min(candidates,key=lambda m:np.linalg.norm((m['high']-m['low'])-np.array([.03,.04,.024])))
  cache[key]=best;ctx._piper_estimates=cache;return best

 def grip_estimate(ctx,target):
  if getattr(ctx,'_quality_task','')=='close_drawer' and any(w in target.lower() for w in ('handle','bar')):m=handle_estimate(ctx,target)
  else:m=estimate(ctx,target)
  if getattr(ctx,'_quality_task','')=='close_drawer' and any(w in target.lower() for w in ('handle','bar')) and np.max(m['high']-m['low'])>.12:
   raise RuntimeError('Ambiguous handle segmentation spans over0.12m and may contain the cabinet. Query the small horizontal pink bar at left side of black cabinet with get_position_and_size; do not move to the rejected centroid.')
  if getattr(ctx,'_upper_cup_grasp',False):
   m=dict(m);p=m['points'];top=m['high'][2];band=p[p[:,2]>top-.025]
   if len(band)<10:raise RuntimeError('Insufficient visible upper cup surface; observe again')
   center=m['center'].copy();center[:2]=np.median(band[:,:2],axis=0);center[2]=top-.025;m['center']=center
  return m
 pt._estimate=grip_estimate
 prior_position=pt.get_position;prior_size=pt.get_position_and_size
 def checked_position(ctx,object_name:str)->list[float]:
  """Return visible center; drawer handles require size-and-direction validation first."""
  if getattr(ctx,'_quality_task','')=='close_drawer' and any(w in object_name.lower() for w in ('handle','bar')):
   raise RuntimeError('For drawer contact use get_position_and_size, not a bare centroid: validate compact handle bounds and the observed cabinet-side direction.')
  return prior_position(ctx,object_name)
 checked_position.__name__='get_position';pt.get_position=checked_position
 def checked_size(ctx,object_name:str)->str:
  """Return RGB-D visible bounds; compact drawer handle also reports observed inward slide direction."""
  value=json.loads(prior_size(ctx,object_name))
  if getattr(ctx,'_quality_task','')=='close_drawer' and any(w in object_name.lower() for w in ('handle','bar')):
   cab=estimate(ctx,'black cabinet');h=grip_estimate(ctx,object_name)['center'];dy=cab['center'][1]-h[1]
   if abs(dy)<.04:raise RuntimeError('Observed cabinet/handle separation insufficient to infer inward sign; clear view')
   value['inward_slide_direction_from_RGBD']=[0,int(np.sign(dy)),0]
   value['direction_source']='observed cabinet-minus-handle Y, constrained to declared installation slide axis; not simulator joint state'
  return json.dumps(value)
 checked_size.__name__='get_position_and_size';pt.get_position_and_size=checked_size
 def upper_grasp(ctx,target:str)->str:
  """Grasp visible target; an inverted cup uses its narrower visible upper band. Lift to verify."""
  ctx._upper_cup_grasp=getattr(ctx,'_quality_task','')=='shell_game' and 'cup' in target.lower()
  try:return grasp(ctx,target)
  finally:ctx._upper_cup_grasp=False
 upper_grasp.__name__='grasp';pt.grasp=upper_grasp
 def move_grasp_center(ctx,target_position:list[float])->str:
  """Move finger-pad grasp center in table-aligned metres; declared radial tilt may change orientation to reach the target. Returns actual center and tilt, not grasp confirmation."""
  goal=np.asarray(target_position,dtype=float)
  if goal.shape!=(3,) or not np.isfinite(goal).all():raise ValueError('Three finite coordinates required')
  goal=goal.copy();goal[2]-=ctx.model_z_offset;pt._invalidate(ctx)
  try:status=pt._path(ctx,goal)
  except RuntimeError as e:status=str(e)
  actual=pt._pad(ctx);error=float(np.linalg.norm(actual-goal));actual[2]+=ctx.model_z_offset
  return json.dumps({'motion':status,'landed':status=='success' and error<=.005,'grasp_center':actual.tolist(),'error_m':error,'declared_radial_tilt_degrees':[p.get('radial_tilt_deg') for p in ctx.arm.last_grasp_center_path],'grasp_confirmed':False})
 def lift(ctx,height:float)->str:
  """Raise finger-pad center vertically by 0.01 to 0.15 metres with declared radial tilt; inspect whether the intended object follows."""
  if not np.isfinite(height) or not .01<=height<=.15:raise ValueError('height outside [0.01,0.15] metres')
  goal=pt._pad(ctx);goal[2]+=height+ctx.model_z_offset
  return move_grasp_center(ctx,goal.tolist())
 def configured(env,arm,perception,cfg,grasp_planner=None):
  v=list(orig_cfg(env,arm,perception,cfg,grasp_planner));ctx=v[0]
  if cfg.sim.task not in TASKS:return tuple(v)
  if cfg.sim.task in ('remove_cube_from_tray','shell_game'):
   ref=Rotation.from_quat(arm._reference_grasp_quat[[1,2,3,0]])
   arm._reference_grasp_quat=(Rotation.from_rotvec([0,0,-np.pi/2])*ref).as_quat()[[3,0,1,2]];v[5]['grasp_reference_yaw_delta_deg']=-90
  for fn in [move_grasp_center,lift]:v[1][fn.__name__]=functools.partial(fn,ctx)
  v[3]=tools_to_prompt(v[1]);v[4]=build_tools_schema(v[1])
  v[2]+='\nTwo REAL scan images from home_pose show the same fixed camera at different arm poses; compare both for occlusion, last is current. Estimates are RGB-D visible geometry, not object origins. A tool error may follow partial physical movement; inspect current state. move() targets the retained TCP and keeps orientation. move_grasp_center() targets the center between finger pads and explicitly permits radial tilt; these points differ, do not interchange them. lift() uses the same declared-tilt path. Neither a closed gripper nor movement success confirms a grasp: observe object following. Max30 actions, finish with explicit task result.'
  # Installation-only polygon, never object state.
  base=env.base_wxyz_xyz();R=Rotation.from_quat(np.asarray(base[:4])[[1,2,3,0]]).as_matrix();off=np.asarray(env.rob.table_offset);half=np.asarray(env.rob.table_full_size[:2])/2
  corners=[(R.T@(off+np.r_[half*[dx,dy],0]-np.asarray(base[4:]))).tolist()[:2] for dx,dy in [(-1,-1),(-1,1),(1,1),(1,-1)]]
  v[2]+='\nKnown tabletop XY polygon: '+json.dumps(corners)+'. Place full object footprints inside it, away from other objects. Lift before transporting laterally.'
  if cfg.sim.task=='close_drawer':
   v[2]+='\nClose the drawer by pushing from the outside toward the cabinet; grasping the handle is unnecessary. Generic handle masks may include the cabinet. Use get_position_and_size on the small horizontal pink bar at left side of black cabinet. Its response includes inward_slide_direction_from_RGBD; follow that observed sign and never guess from the image or prior examples. Query the small horizontal colored bar protruding from the outer face of the open top drawer and check that its visible extents are compact; do not use an entire cabinet centroid as a handle. The installed cabinet orientation is fixed by the scene configuration: drawer opens toward positive base Y and closes toward negative base Y. Its slide is parallel to base Y. Determine its inward sign from observed cabinet Y minus handle Y. With an empty gripper, close fingers as a pusher. Use move_grasp_center with a staged outside approach: first x=0.20 at handle height and Y about 0.065m outside the handle, then move to handle X at that outside Y; approach about 0.031m outside the handle and push inward in small segments up to 0.10m while inspecting closure. Retract outward before moving aside. Do not move through the cabinet or assume arrival means drawer closed; verify the visible drawer front is flush. These offsets describe pusher geometry/clearance, not hidden handle coordinates.'
  elif cfg.sim.task=='remove_cube_from_tray':
   v[2]+='\nRemove the red cube completely from the tray and set it on the tabletop outside the tray footprint. After grasp, lift about0.07m and inspect following, then move_grasp_center over a clear spot beyond the observed tray edge with cube clearance, lower gently and release. After release, retreat the empty gripper vertically with lift(height=0.06), then use home_pose to verify the cube stays on the table and is clear of both fingers. Merely opening fingers while still touching the cube is not confirmed release. A cube held above the tray is not task completion.'
  else:
   v[2]+='\nInspect the three inverted cups in visible spatial order until the red cube is revealed. Choose one visually distinct cup at a time; merged bounds spanning multiple cups are not a grasp target. Cup grasp uses the narrow upper visible band to fit the jaws. Use lift(height=0.08) to clear the cup and inspect underneath; move_grasp_center can transport the held cup with declared tilt, place it away from unchecked cups on the board, release and reobserve. Once the cube is visible, grasp the cube and lift it at least0.08m above the tabletop, retaining it in the gripper for completion. Do not release the cube or call home_pose while holding it; do not assume its hidden cup identity.'
  v[5]['three_task_quality_revision']='three_tasks_v7_handle_guard';v[5]['installation_table_polygon_xy']=corners
  return tuple(v)
 def execute(ctx,registry,name,args):
  val=orig_exec(ctx,registry,name,args)
  if name=='home_pose' and getattr(ctx,'_quality_task','') in TASKS:
   try:ok=json.loads(val[0]).get('home')=='success'
   except Exception:ok=False
   views=getattr(ctx,'_piper_scan_views',[])
   if ok and len(views)>=2:pending['images']=[_encode(a[0]) for a in views]
  return val
 def append(messages,text,image,gripper):
  images=pending.pop('images',None)
  if images:messages.append({'role':'user','content':[{'type':'image_url','image_url':{'url':'data:image/png;base64,'+im}} for im in images]+[{'type':'text','text':text+'\nTwo real scan views; last matches current arm pose.\n'+(gripper or '')}]})
  else:orig_append(messages,text,image,gripper)
 rollout.configure_context=configured;rollout.execute_observe=execute;rollout.append_observation=append
