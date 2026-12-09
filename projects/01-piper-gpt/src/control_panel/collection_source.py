"""Load verified collector source with explicit hardware-only boundary adapters."""
import ast,base64,dataclasses,hashlib,importlib,inspect,io,json,pathlib,sys,types,typing
import numpy as np
from PIL import Image

def verify_reference(root):
    root=pathlib.Path(root);manifest=json.loads((root/'manifest.json').read_text())
    for name,entry in manifest['files'].items():
        if hashlib.sha256((root/name).read_bytes()).hexdigest()!=entry['sha256']:raise ValueError('采集源码校验不一致：'+name)
    return manifest

def selected(root,relative,names,scope):
    path=pathlib.Path(root)/relative;tree=ast.parse(path.read_text(encoding='utf8'));nodes=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names]
    if {n.name for n in nodes}!=set(names):raise ValueError('Collector function missing: '+str(names))
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),scope)

def prepare(root,refresh,capture_robot_boxes,filter_points,finger_hulls):
    """Runs in a fresh worker process, never in the web-server interpreter."""
    verify_reference(root);root=pathlib.Path(root);sys.path[:0]=[str(pathlib.Path(__file__).parent/'math_vendor'),str(root/'source'),str(root/'runtime')]
    from scipy.spatial.transform import Rotation
    from faults import HardwareFault,StopRequested
    tools=types.ModuleType('guava.tools.tools');tools.__dict__.update(np=np,json=json,base64=base64,io=io,Image=Image,dataclass=dataclasses.dataclass,Any=typing.Any,RoboEnv=object,RobotArm=object)
    sys.modules[tools.__name__]=tools
    selected(root,'source/guava/tools/tools.py',{'ToolContext','_encode','_unproject_pointclouds','_remove_statistical_outliers','_move_feedback','_grasp_feedback','_branch_grasp_target','_gripper_state_text'},tools.__dict__)
    tools._refresh=refresh
    original_state=tools._gripper_state_text
    # The source's 70mm denominator is a hardware constant, not tool semantics.
    def gripper_state(ctx):
        text=original_state(ctx);percent=round(np.clip(ctx.arm.gripper_width()/ctx.arm.cfg.gripper_max_width_m*100,0,100))
        import re
        return re.sub(r'and \d+% of maximum width\.',f'and {percent}% of maximum width.',text)
    tools._gripper_state_text=gripper_state
    tools.make_tool_registry=lambda ctx:importlib.import_module('guava.tools.piper_tools').registry(ctx)
    from guava.collection import rollout
    from guava.collection.trial import _init_messages
    # Keep the original query/action/observation loop. Replace only the final
    # simulator reward/check_success finalisation; real success stays unknown.
    path=root/'source/guava/collection/rollout.py';tree=ast.parse(path.read_text());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='continue_rollout')
    cut=next(i for i,n in enumerate(fn.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='reward' for t in n.targets))
    fn.body=fn.body[:cut]+ast.parse('return _real_finish(locals())').body
    def finish(values):
        return types.SimpleNamespace(messages=values['messages'],steps=values['steps'],runtime_metadata=values['runtime'],quality={'end_reason':values['end_reason'],'terminal':values['terminal'],'action_count':values['prior_actions'],'diagnostics':values['diagnostics'],'task_success':None,'eligible':False},success=None,final_reward=None)
    rollout.__dict__['_real_finish']=finish;ast.fix_missing_locations(fn);exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),rollout.__dict__)
    # MuJoCo reads in the self mask are replaced with the same robot-owned CAD
    # and time-matched real joint feedback. No object truth is supplied.
    for name in ['robot_self_filter_v2','robot_self_filter_v48']:
        module=importlib.import_module(name);module.capture_robot_boxes=capture_robot_boxes;module.filter_points=filter_points
    visible=importlib.import_module('visible_approach_v38');vpath=root/'runtime/visible_approach_v38.py';vtree=ast.parse(vpath.read_text());vfn=next(n for n in vtree.body if isinstance(n,ast.FunctionDef) and n.name=='select')
    first=next(i for i,n in enumerate(vfn.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='m' for t in n.targets))
    last=next(i for i,n in enumerate(vfn.body[first:],first) if isinstance(n,ast.For) and isinstance(n.target,ast.Name) and n.target.id=='gid')
    vfn.body=vfn.body[:first]+ast.parse('hulls = _hardware_finger_hulls(ctx)').body+vfn.body[last+1:];ast.fix_missing_locations(vfn);visible.__dict__['_hardware_finger_hulls']=finger_hulls;exec(compile(ast.Module(body=[vfn],type_ignores=[]),str(vpath),'exec'),visible.__dict__)
    # Tag the current tool/target for contact geometry. The policy and requested
    # action are unchanged. BaseException hardware faults are never swallowed.
    execute=rollout.execute_observe
    def execute_real(ctx,registry,name,args):
        ctx.driver.before_tool(ctx,name,args)
        try:
            answer=execute(ctx,registry,name,args)
            if not answer[1] and hasattr(ctx.driver,'failed_tool_feedback'):
                values=list(answer);feedback=ctx.driver.failed_tool_feedback();values[0]=str(values[0])+'\n'+feedback;values[4]=str(values[4])+'\n'+feedback;answer=tuple(values)
            return answer
        finally:ctx.driver.after_tool(ctx,name,args)
    rollout.execute_observe=execute_real
    return rollout,tools,_init_messages

def install_patches(root,output,task):
    import importlib
    import runtime_support,quality_runtime,three_task_runtime,single_view_runtime,canonical_tools_runtime
    runtime_support.install_protocol(output);quality_runtime.install(output);three_task_runtime.install(output);single_view_runtime.install();canonical_tools_runtime.install()
    import motion_contract_apple_v34
    motion_contract_apple_v34.install()
    if task=='remove_cube_from_tray':importlib.import_module('motion_contract_tray_v26').install()
    for name in ['juice_tip_feedback_v39','red_tip_feedback_v38','tray_tip_feedback_v26','shell_tip_feedback_v44','robot_self_filter_v48','shell_spatial_instances_v47','shell_observation_guard_v1','observation_clearance_v1','shell_current_view_v1']:
        importlib.import_module(name).install()
    import drawer_observation,production_adapters,feedback_contract
    drawer_observation.install();production_adapters.install_budget_message();feedback_contract.install()
    # The campaign's shell-specific reminder has no simulator dependency.
    if task=='shell_game':
        from guava.collection import rollout
        configure=rollout.configure_context
        def configured(*a,**k):
            v=list(configure(*a,**k));v[2]+='\nTrack which cups you have already checked using their observed positions and your recorded placement goals. Do not recheck a moved cup merely because its left/middle/right ordering changed. Use current RGB-D observations to identify the remaining unchecked cups; stop when the red cube is visibly grasped and lifted. Stay within the configured decision budget.';return tuple(v)
        rollout.configure_context=configured
