"""Frozen Piper hardware adaptation; historical checkpoints retain their original model."""
import json,pathlib,random
REVISION='cad-tip-official-v1'

def install(spec,out):
 from branch_eligibility import install as branch_fix
 branch_fix()
 from drawer_recovery import install as drawer_branch
 drawer_branch()
 profile={'revision':REVISION,'geometry':'original-CAD-convex-hulls','juice_mass_kg':None}
 if spec.get('kind','base')=='branch':
  # No silent model/mass conversion of old checkpoints.
  parent=pathlib.Path(spec['parent_path']).parent
  file=parent/'model_profile.json'
  profile=json.loads(file.read_text()) if file.exists() else {'revision':'legacy-parent-model','geometry':'restored-original-parent','juice_mass_kg':None}
  if spec['task']=='shell_game' and profile['revision']!=REVISION:raise ValueError('Shell recovery requires repaired-model parent; legacy parent not eligible')
  if spec['task']=='apple_juice_order' and not (profile.get('juice_mass_kg') is not None and .070<=profile['juice_mass_kg']<=.140):raise ValueError('No compatible 70-140g juice parent; preserve legacy checkpoint unchanged')
 (out/'model_profile.json').write_text(json.dumps(profile,indent=2))
 if profile['revision']!=REVISION:
  install_budget_message()
  return profile
 from geometry_cadhull_v22 import install as geometry
 geometry()
 if spec['task']=='apple_juice_order':
  mass=profile.get('juice_mass_kg')
  if mass is None:mass=random.Random(spec['seed']).uniform(.070,.140)
  profile.update(juice_mass_kg=mass,juice_mass_source='user-approved simulation/procurement range; not measured',juice_density_kg_m3=mass/.0001379499783330247)
  from guava.sim.tasks.apple_juice_order import JuiceObject
  original=JuiceObject._get_object_subtree
  def subtree(self):
   obj=original(self)
   for g in obj.iter('geom'):
    if g.get('class')=='collision' or (g.get('mesh') or '').endswith('collision_mesh_0'):g.set('density',str(profile['juice_density_kg_m3']))
   return obj
  JuiceObject._get_object_subtree=subtree
 (out/'model_profile.json').write_text(json.dumps(profile,indent=2))
 # Each module keeps the same public tool names; observations never contain object truth.
 from motion_contract_apple_v34 import install as motion
 motion()
 if spec['task']=='remove_cube_from_tray':
  from motion_contract_tray_v26 import install as tray_motion
  tray_motion()
 for name in ['juice_tip_feedback_v39','red_tip_feedback_v38','tray_tip_feedback_v26','shell_tip_feedback_v44','robot_self_filter_v48','shell_spatial_instances_v47','shell_observation_guard_v1','observation_clearance_v1','shell_current_view_v1']:
  __import__(name).install()
 from guava.collection import rollout
 previous=rollout.configure_context
 def configured(*args,**kwargs):
  v=list(previous(*args,**kwargs))
  if v[5]['task_key']=='shell_game':v[2]+='\nTrack which cups you have already checked using their observed positions and your recorded placement goals. Do not recheck a moved cup merely because its left/middle/right ordering changed. Use current RGB-D observations to identify the remaining unchecked cups; stop when the red cube is visibly grasped and lifted. Stay within the configured decision budget.'
  return tuple(v)
 rollout.configure_context=configured
 from drawer_observation import install as drawer_view
 drawer_view()
 install_budget_message()
 return profile

def install_budget_message():
 from guava.collection import rollout
 previous=rollout.configure_context
 def configured(env,arm,perception,cfg,grasp_planner=None):
  v=list(previous(env,arm,perception,cfg,grasp_planner))
  v[2]+=f'\nThis task uses the official turn_budget={cfg.turn_budget}. A terminal reply consumes a decision turn. Complete within this budget; it is not extended for retries or recovery. The official global cap of 30 tool actions including parent history also applies. A exhausted budget is not evidence of task success.'
  return tuple(v)
 rollout.configure_context=configured

def verify_mass(env,profile,out):
 if profile.get('juice_mass_kg') is None:return
 m=env.rob.sim.model._model
 bodies=[i for i in range(m.nbody) if 'juice' in (m.body(i).name or '').lower()]
 mass=float(sum(m.body_mass[i] for i in bodies));target=profile['juice_mass_kg']
 assert abs(mass-target)<1e-6,('compiled juice mass mismatch',mass,target)
 (out/'compiled_juice_mass.json').write_text(json.dumps({'mass_kg':mass,'target_kg':target,'bodies':[{'name':m.body(i).name,'mass':float(m.body_mass[i]),'inertia':m.body_inertia[i].tolist()} for i in bodies]},indent=2))
