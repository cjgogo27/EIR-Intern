"""Read-only joint monitor for the panel: no enable, no command, no motion."""
import json,math,pathlib,sys,threading,time
_lock=threading.Lock();_cache={'at':0.0,'value':None}

def read(deployment,max_age_s=0.8):
    with _lock:
        if _cache['value'] is not None and time.time()-_cache['at']<max_age_s:return _cache['value']
        value=_read(deployment);_cache.update(at=time.time(),value=value);return value

def _read(deployment):
    try:
        if (pathlib.Path(__file__).resolve().parent/'JOINT_MONITOR_PAUSED').exists():
            return {'ok':False,'error':'监视器已暂停（机械臂运动中）','at':time.time(),'paused':True}
        d=json.loads(pathlib.Path(deployment).read_text())
        cfg=json.loads(pathlib.Path(d['config_path']).read_text())
        if cfg['legacy_vendor_root'] not in sys.path:sys.path.insert(0,cfg['legacy_vendor_root'])
        from real_deploy.lib.piper_io import PiperReal
        from piper_sdk import C_PiperInterface_V2
        robot=PiperReal(can_name=cfg['can_interface'],
            sdk_factory=lambda ch:C_PiperInterface_V2(ch,start_sdk_joint_limit=False,start_sdk_gripper_limit=False))
        try:
            robot.connect(wait_s=2);s=robot.read_state(wait_s=.4)
            q=list(s.joints_rad);lim=cfg['joint_limits_rad']
            margins=[min(q[i]-lim[i][0],lim[i][1]-q[i]) for i in range(6)]
            return {'ok':all(m>=0 for m in margins),
                    'joints_deg':[round(math.degrees(v),2) for v in q],
                    'limits_deg':[[round(math.degrees(lim[i][0]),1),round(math.degrees(lim[i][1]),1)] for i in range(6)],
                    'margin_deg':[round(math.degrees(m),1) for m in margins],
                    'ctrl_mode':s.ctrl_mode,'enabled':s.enabled,'arm_status':s.arm_status,'err_code':s.err_code,
                    'frame_age_ms':[round(v*1000,1) for v in s.raw.get('frame_ages_s',[])],
                    'hardware_commands_sent':False,'at':time.time()}
        finally:
            try:robot._sdk.DisconnectPort()
            except Exception:pass
    except Exception as exc:
        return {'ok':False,'error':type(exc).__name__+': '+str(exc),'at':time.time()}
