"""Explicit passive CAN feedback check; never initializes or controls the arm."""
import json,pathlib,re,sys,time

def inspect(config,robot_factory,interface_root=pathlib.Path('/sys/class/net')):
    name=config.get('can_interface','')
    result={'connected':False,'control_ready':False,'interface':name,'hardware_commands_sent':False}
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,15}',name):
        return dict(result,message='配置中的 CAN 接口名无效。',error_code='invalid_interface')
    path=interface_root/name
    if not path.is_dir():
        return dict(result,message=f'配置的 CAN 接口 {name} 不存在，请核查本站接口名。',error_code='interface_missing')
    if (path/'type').read_text().strip()!='280':
        return dict(result,message=f'{name} 不是 CAN 接口。',error_code='not_can')
    if not int((path/'flags').read_text().strip(),16)&1:
        return dict(result,message=f'CAN 接口 {name} 尚未启用。',error_code='interface_down')
    robot=None
    try:
        robot=robot_factory(name);robot.connect(wait_s=2)
        state=robot.read_state(wait_s=.3).as_dict()
        ready=bool(state['enabled'] and state['ctrl_mode']==1 and all(state[k]==0 for k in ['arm_status','err_code','motion_status']))
        message='CAN 已连接、已使能且空闲；开始前仍会复查。' if ready else ('CAN 已连接，当前为示教模式；尚未交还 CAN 控制。' if state['ctrl_mode']==2 else 'CAN 已连接，但尚未满足执行条件；请按页面完成设备准备。')
        return dict(result,connected=True,control_ready=ready,robot=state,message=message)
    except Exception as exc:
        return dict(result,message=f'接口 {name} 存在，但未取得完整的新鲜机械臂反馈：{exc}',error_code='feedback_unavailable')
    finally:
        if robot is not None and getattr(robot,'_sdk',None) is not None:
            robot._sdk.DisconnectPort()

def main():
    deployment=json.loads(pathlib.Path(sys.argv[1]).read_text());config=json.loads(pathlib.Path(deployment['config_path']).read_text())
    sys.path.insert(0,config['legacy_vendor_root'])
    from real_deploy.lib.piper_io import PiperReal
    from piper_sdk import C_PiperInterface_V2
    # Disable SDK automatic limit queries as well as ConnectPort initialization.
    factory=lambda name:PiperReal(can_name=name,sdk_factory=lambda channel:C_PiperInterface_V2(channel,start_sdk_joint_limit=False,start_sdk_gripper_limit=False))
    print(json.dumps(inspect(config,factory),ensure_ascii=False))

if __name__=='__main__':main()
