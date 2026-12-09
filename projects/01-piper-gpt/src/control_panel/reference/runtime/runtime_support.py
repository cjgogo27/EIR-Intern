"""Collection-only protocol, native prechecks and checkpoint-derived recovery.
Automated prechecks do NOT constitute final physical/visual training approval.
"""
import copy, hashlib, importlib.util, json, pathlib, re

def dump(path, value):
 p=pathlib.Path(path); tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(value,indent=2,ensure_ascii=False));tmp.replace(p)

def install_protocol(out):
 from guava.collection import rollout
 configure=rollout.configure_context; formatter=rollout._fmt_tool_result
 def configured(*args,**kwargs):
  values=list(configure(*args,**kwargs))
  values[2]+='\n\nOutput protocol reminder: For an action, output exactly <think>A brief public action rationale.</think><tool_call>{"name":"tool_name","arguments":{}}</tool_call> using one valid tool and its actual required arguments. Do not output Markdown fences or commentary outside these tags. For termination, output Task complete. or Task failed. Use only observations and actual tool feedback. Release is a command; verify measured aperture and the resulting image before claiming the fingers opened fully.'
  values[2]+="\n\nCRITICAL INTERACTIVE TURN BOUNDARY: You are selecting the NEXT SINGLE ACTION in a live simulator, not writing a demonstration or a full solution. Your reply must contain ONE action only. End your entire response immediately after the first closing </tool_call> tag and WAIT for the next real observation. Never generate any future action, result, success claim or additional <think> block in this response. Tool argument JSON must be ordinary JSON with literal double quotes. Write at most two short sentences of public action rationale. Any reply containing more than one action is invalid and will not be executed. Select only the next action from the current image, state and actual feedback."
  values[5]['collection_protocol_revision']='overnight_four_v2'
  return tuple(values)
 def formatted(name,args,result):
  if name=='release':return f'Release returned {result}. Check the measured aperture and image before confirming release.'
  return formatter(name,args,result)
 def checked(provider,messages,cfg,registry,diagnostics):
  for attempt in range(cfg.max_retries):
   try:
    from single_view_runtime import normalize_observation
    if messages:messages[-1]=normalize_observation(messages[-1])
    tc=rollout.query_tool_call(provider,messages,cfg);rollout.validate_decision(tc,registry);return tc
   except (ValueError,KeyError,TypeError) as exc:
    entry={'kind':'rejected_completion','attempt':attempt+1,'error_type':type(exc).__name__,'reason':str(exc)[:1000]}
    diagnostics.append(entry)
    # The correction is appended to the REAL current user observation and exported.
    note='Protocol validation: previous reply was rejected and no action executed. '+str(exc)[:300]+'. Return ONE corrected action with balanced JSON braces, or a valid terminal reply.'
    if messages and messages[-1].get('role')=='user':
     if isinstance(messages[-1]['content'],str):messages[-1]['content']+='\n'+note
     else:messages[-1]['content'].append({'type':'text','text':note})
    with (out/'rejected_completions.jsonl').open('a') as f:f.write(json.dumps(entry)+'\n')
  raise ValueError('Three invalid completions; no rejected action was executed')
 rollout.configure_context=configured;rollout._fmt_tool_result=formatted;rollout.query_checked=checked

def audit_record(path,out,actions,teacher_quality,hold,kind):
 from PIL import Image
 spec=importlib.util.spec_from_file_location('project_filter',pathlib.Path('scripts/filter_trajectories.py'))
 module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 raw=json.loads(path.read_text());record=copy.deepcopy(raw);md=module.metadata(record)
 # Original raw remains quarantined. This in-memory view evaluates other rules.
 md['quality']['eligible']=bool(teacher_quality.get('eligible'));record['metadata']=json.dumps(md)
 errors,warnings,fingerprint=module.inspect_record(record,path)
 messages=raw.get('conversations',[]);parsed=[]
 for i,msg in enumerate(messages):
  if msg.get('from')!=('human' if i%2==0 else 'gpt'):errors.append('role_order')
  if msg.get('from')=='gpt':
   if type(msg.get('loss')) is not bool:errors.append('invalid_loss_mask')
   if '<tool_call>' in msg.get('value',''):
    m=re.fullmatch(r'\s*<think>\s*(.+?)\s*</think>\s*<tool_call>\s*(\{.*\})\s*</tool_call>\s*',msg['value'],re.S)
    if not m:errors.append('strict_action_format')
    else:parsed.append(json.loads(m[2]))
 if kind=='base':
  actual=[{'name':a['tool'],'arguments':a['arguments']} for a in actions]
  if parsed!=actual:errors.append('execution_transcript_mismatch')
 for filename in raw.get('images',[]):
  try:
   with Image.open(filename) as im:
    if im.size!=(640,480):errors.append('image_resolution')
    im.verify()
  except Exception:errors.append('image_decode_failure')
 if not hold or not all(x['original_success'] for x in hold):errors.append('post_terminal_success_not_maintained')
 if not (out/'physical_state.jsonl.gz').exists():errors.append('missing_physics')
 video=list((out/'native'/('videos' if kind=='base' else 'videos_branch')).glob('*.mp4'))
 if not video or video[0].stat().st_size<1000:errors.append('missing_video')
 if md.get('runtime',{}).get('perception')!='sam3':errors.append('teacher_perception_not_sam3')
 errors=sorted(set(errors));passed=not errors
 result={'collection_precheck_passed':passed,'errors':errors,'warnings':warnings,'fingerprint':fingerprint,'raw_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'training_eligible':False,'agent_consistency_review':'pending','independent_physical_visual_review':'pending','kind':kind,'native_path':str(path)}
 if passed and kind=='base':
  parent=out/'branch_parent.json'
  md['quality'].update(eligible=True,training_eligible=False,scope='collection-quality parent only; final visual and reasoning review pending')
  record['metadata']=json.dumps(md);dump(parent,record);result['branch_parent_path']=str(parent)
 dump(out/'automated_audit.json',result);return result

def list_branches(out,index,cfg,parent):
 from guava.collection.branch import make_branch_specs
 from guava.collection.checkpoint import load_from_disk
 specs=make_branch_specs(list(cfg.sim.object_aliases),cfg.sim.object_aliases)
 allowed=['grasp_failure','object_moved_align','drop_during_transport','wrong_approach_side']
 if cfg.sim.task=='close_drawer':allowed.append('drawer_reopened_after_push')
 rows=[]
 for p in sorted((out/'native/checkpoints').glob('*.pkl')):
  ck=load_from_disk(p)
  for name in allowed:
   s=specs[name]
   if ck.tool_name in s.trigger_actions and s.trigger_condition(ck):
    rows.append({'parent_index':index,'parent_path':parent,'checkpoint':str(p),'checkpoint_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'branch_type':name,'turn':ck.turn_idx})
 if cfg.sim.task=='apple_juice_order':
  profile=json.loads((out/'model_profile.json').read_text())
  for row in rows:row['juice_mass_profile_valid']=profile.get('juice_mass_kg') is not None and .070<=profile['juice_mass_kg']<=.140
 # Every distinct eligible checkpoint/type may be attempted once; dispatcher deduplicates.
 return sorted(rows,key=lambda r:(r['turn'],allowed.index(r['branch_type'])))

def run_recovery(env,arm,sam,provider,cfg,index,spec,out,sample):
 import numpy as np
 from guava.collection import rollout, branch
 from guava.collection.checkpoint import load_from_disk
 p=pathlib.Path(spec['checkpoint'])
 if hashlib.sha256(p.read_bytes()).hexdigest()!=spec['checkpoint_sha256']:raise ValueError('Parent checkpoint hash changed')
 ck=load_from_disk(p)
 context,registry,system,tools_text,tools_schema,runtime=rollout.configure_context(env,arm,sam,cfg)
 specs=branch.make_branch_specs(list(cfg.sim.object_aliases),cfg.sim.object_aliases)
 selected=specs[spec['branch_type']];np.random.seed(spec['seed']);perturbation=selected.make_perturbation(ck)
 import recovery_runner
 original_restore=recovery_runner.restore_snapshot
 def restore(*args,**kwargs):
  result=original_restore(*args,**kwargs)
  dump(out/'restored_parent_state.json',{'restore_check':result,'state':sample('restored_parent')})
  return result
 recovery_runner.restore_snapshot=restore
 try:
  traj=recovery_runner.run_branch(env=env,arm=arm,ctx=context,registry=registry,tools_text=tools_text,tools_schema=tools_schema,provider=provider,cfg=cfg,ck=ck,spec=selected,perturbation=perturbation,branch_id=index,pass_history=True,traj_path=pathlib.Path(spec['parent_path']),base_trial_id=spec['parent_index'])
  traj.branch_metadata.update(generation_seed=spec['seed'],checkpoint_sha256=spec['checkpoint_sha256'],parent_final_training_review='pending')
  return traj
 finally:recovery_runner.restore_snapshot=original_restore
