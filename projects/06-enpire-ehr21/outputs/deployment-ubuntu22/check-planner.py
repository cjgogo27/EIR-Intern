"""GPU path preview plus rejection checks; imports no robot controller."""
import json, sys, time
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root))
from enpire.env.forge.piper.station import PiperStation
from enpire.env.forge.piper.planning import PiperPlanner,SOFT_COLLISION_LINKS
out=Path(__file__).resolve().parent
station=PiperStation.load(root/'.local/stations/piper.yaml')
planner=PiperPlanner(out/'artifacts/model-planning',station)
world={'frame':'base_link','source':'Synthetic offline deployment test obstacle',
       'boxes':[{'name':'test_obstacle','center_m':[1.5,1.5,0.5],
                 'size_m':[0.1,0.1,0.1],'rpy_deg':[0,0,0]}]}
start=np.array([0,.3,-.6,0,.3,0]);goal=start.copy();goal[0]=.1
started=time.monotonic()
result=planner.plan(start,goal,world,0)
(out/'planner-preview.json').write_text(json.dumps(result,indent=2)+'\n')
assert result['success'],result
assert result['collision_checked'] and result['joint_limits_checked'] and result['fingertip_floor_checked']
assert result['validation']['valid'] and not result['executable'] and not result['hardware_accessed']
model=planner.model
bad=start.copy();bad[0]=model.kin.upper[0]+.1
limit_check=model.check(bad,world)
assert not limit_check['valid']
idx=next(i for i,n in enumerate(model.names) if n not in SOFT_COLLISION_LINKS and n!='base_link')
blocked={'frame':'base_link','source':'Synthetic overlapping obstacle for rejection validation',
 'boxes':[{'name':'overlap','center_m':model.spheres(start)[idx].tolist(),
           'size_m':[.1,.1,.1],'rpy_deg':[0,0,0]}]}
collision_check=model.check(start,blocked)
assert not collision_check['valid'] and collision_check['reason']=='world_collision'
summary={'success':True,'path_points':len(result['path_rad']),
 'checked_samples':result['validation']['checked_samples'],
 'environment_collision_checked':True,'joint_limits_checked':True,'fingertip_floor_checked':True,
 'joint_limit_rejection':limit_check,'world_collision_rejection':collision_check,
 'self_collision_policy':'Existing supplied Piper policy retained; self-collision disabled in source',
 'elapsed_seconds':round(time.monotonic()-started,2),'hardware_accessed':False,'executable':False}
(out/'planner-check.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2),flush=True)
planner.close()
