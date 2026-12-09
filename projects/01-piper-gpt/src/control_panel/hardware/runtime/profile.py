"""Validate unchanged historical calibration without claiming a new calibration."""
import pathlib,json,hashlib,numpy as np
def validate_profile(cfg,cal):
    if cal.get('profile')!='pinned_historical_success_20261013' or cal.get('candidate_depth_corrections_applied') is not False:raise ValueError('Historical profile required')
    values={}
    for key,ref in cal['references'].items():
        raw=pathlib.Path(ref['path']).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=ref['sha256']:raise ValueError('Calibration source changed: '+key)
        values[key]=json.loads(raw)
    for key,actual in [('T_base_top',values['extrinsics']['T_base_top']),('T_link6_wrist',values['extrinsics']['T_link6_wrist']),('rgb_K',values['top_intrinsics']['K']),('rgb_D',values['top_intrinsics']['D'])]:
        if not np.allclose(cal[key],actual,atol=1e-12):raise ValueError('Profile differs from unchanged historical source: '+key)
    if not np.allclose(cfg['tcp_offset_m'],np.array(values['tcp']['T_reference_tcp'])[:3,3],atol=1e-12):raise ValueError('TCP definition changed')
    setback=values['tcp']['definition']['setback_from_tip_mm']/1000
    if not np.allclose(np.array(cfg['tip_offset_m'])-cfg['tcp_offset_m'],[0,0,setback],atol=1e-12):raise ValueError('Measured finger-tip setback changed')
    if cfg['gripper_max_width_m']!=.1:raise ValueError('100mm physical profile required')
    cal['reference_hashes_checked']=True
