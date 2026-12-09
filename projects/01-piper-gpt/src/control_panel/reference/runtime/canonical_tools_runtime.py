"""Future collection uses the existing nine Piper tools accepted by the official native format.
Unsupported tools are not renamed, silently expanded or executed behind the transcript.
"""
CANONICAL = {'move','grasp','align','get_position','get_position_and_size','close_gripper','release','rotate','home_pose'}

def install():
    from guava.collection import rollout
    from guava.tools.schema import tools_to_prompt,build_tools_schema
    configure=rollout.configure_context
    def configured(*args,**kwargs):
        v=list(configure(*args,**kwargs));v[1]={name:fn for name,fn in v[1].items() if name in CANONICAL}
        # Remove obsolete paragraphs that instructed the teacher to call unregistered extensions.
        v[2]='\n'.join(line for line in v[2].splitlines() if 'move_grasp_center' not in line and 'lift(' not in line)
        v[2]+='\nUse only the tools in Available tools. move targets the displayed TCP position and retains orientation; grasp and align account for the declared grasp-center offset internally. A lift must be an explicit move from the current TCP pose. If rotation is needed, use an explicit rotate action and inspect its feedback. Do not treat the center between the fingers as the displayed TCP. A failed move can have executed partially: plan from the new observed state.'
        task=v[5]['task_key']
        if task=='close_drawer':
            v[2]+='\nPush the drawer inward from outside using an empty closed gripper. Query get_position_and_size for the compact visible handle and use inward_slide_direction_from_RGBD. Stage the approach outside the cabinet, use explicit TCP move steps, retract outward, then home_pose and inspect whether the drawer is flush. Never move through the cabinet or infer closure from arrival alone.'
        elif task=='remove_cube_from_tray':
            v[2]+='\nGrasp the red cube, use explicit move to raise the current TCP about 0.07m, and inspect following. Transport above a clear tabletop spot beyond the visible tray footprint, lower gently and release. Retract vertically using move before home_pose; verify the cube rests outside the tray and away from both fingers.'
        elif task=='shell_game':
            v[2]+='\nInspect distinct inverted cups one at a time. Reject merged cup masks. After grasping the narrow visible upper cup band, raise the current TCP with explicit move and inspect underneath. Put each inspected cup on a clear tabletop spot. Once the red cube is revealed, grasp and raise it at least 0.08m above the tabletop, retaining it. Do not call home_pose or release while holding the target cube.'
        v[3]=tools_to_prompt(v[1]);v[4]=build_tools_schema(v[1]);v[5]['native_tool_contract']='existing-nine-tools-no-hidden-expansion-v1';return tuple(v)
    rollout.configure_context=configured
