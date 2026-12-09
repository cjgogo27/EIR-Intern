"""Offline collector characterization in a fresh interpreter. No hardware/API."""
import pathlib,sys,json,tempfile,threading,types,inspect
import numpy as np
P=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(P))
from collection_worker import run
from faults import HardwareFault

class Geometry:
    @property
    def fk(self):return self
    def link6_transform(self,q):return self.tcp_pose(q)
    def tcp_pose(self,q):
        T=np.diag([1.,-1.,-1.,1.]);T[:3,3]=[.25,0,.25];return T
class Driver:
    def __init__(self):
        self.cfg={'sam_url':'http://127.0.0.1:1'};self.cal={};self.geometry=Geometry();self.table_height=.02;self.physical_execution=False;self.frames=0;self.calls=[]
    def checkpoint(self):pass
    def state(self):return {'joints_rad':[0]*6,'gripper_m':.1}
    def opening(self):return .1
    def capture(self,ctx):
        self.frames+=1;ctx.last_rgb=np.full((48,64,3),self.frames,dtype=np.uint8);ctx.last_depth=np.ones((48,64),np.float32);ctx.last_K=np.array([[50,0,32],[0,50,24],[0,0,1.]]);ctx.last_pose_mat=np.eye(4);ctx.last_timestamp=self.frames
    def set_table_region(self,ctx):self.environment.rob.table_offset=np.array([.25,0,.02]);self.environment.rob.table_full_size=np.array([.5,.5,.02])
    def before_tool(self,ctx,name,args):self.calls.append((name,args))
    def after_tool(self,*args):pass
    def failed_tool_feedback(self):return 'Measured real backend feedback: partial execution is possible; do not assume rollback; current_tcp_base_m=[0.25,0,0.25]'
class Provider:
    def __init__(self,rows):self.rows=iter(rows);self.received=[]
    def complete(self,messages,**kwargs):
        self.received.append(json.loads(json.dumps(messages)));content=next(self.rows);return {'choices':[{'message':{'content':content},'finish_reason':'stop'}]}

def main():
    task_id=sys.argv[1];mode=sys.argv[2] if len(sys.argv)>2 else 'protocol';catalog=json.loads((P/'catalog.json').read_text());task=next(t for t in catalog['tasks'] if t['id']==task_id);root=pathlib.Path(sys.argv[3]) if len(sys.argv)>3 else P/'reference' if (P/'reference').is_dir() else P.parent/'work/collection_real_alignment_20261018/frozen_reference';driver=Driver();reference=None
    if mode=='recovery':
        reference=json.loads((P/'tests/recorded_apple_actions.json').read_text());responses=['<think>Observed fixture state and returned feedback determine the next action.</think><tool_call>'+json.dumps({'name':row['tool'],'arguments':row['arguments']})+'</tool_call>' for row in reference]+['Task complete.']
    elif mode=='fatal':responses=['<think>Fixture tests fault handling.</think><tool_call>{"name":"get_position","arguments":{"target_name":"can"}}</tool_call>','Task complete.']
    else:responses=['Task failed.']
    provider=Provider(responses);index=0
    def replace(registry):
        result={}
        for name,fn in registry.items():
            def wrapped(_name=name,**kwargs):
                nonlocal index
                if mode=='fatal':raise HardwareFault('Fixture CAN error')
                row=reference[index];index+=1;assert row['tool']==_name and row['arguments']==kwargs
                if not row['ok']:raise RuntimeError(row['result'].removeprefix('Error: '))
                return row['result']
            wrapped.__signature__=inspect.signature(fn);result[name]=wrapped
        return result
    with tempfile.TemporaryDirectory() as folder:
        output=pathlib.Path(folder)
        try:result=run({'collection_reference_root':str(root),'api_base_url':'http://127.0.0.1:1'},task,output,threading.Event(),lambda *a:None,driver,provider,replace if mode in ['recovery','fatal'] else None)
        except HardwareFault:
            assert mode=='fatal';assert len(provider.received)==1;print(json.dumps({'fatal_escaped':True,'further_api_calls':0}));return
        protocol=json.loads((output/'effective_protocol.json').read_text());schema={x['function']['name']:x['function']['parameters'] for x in protocol['tools_schema']}
        assert len(schema)==9 and 'move_grasp_center' not in schema and result['verified_success'] is None
        assert 'return exactly one JSON' not in protocol['system_prompt']
        assert protocol['max_tokens']==2048
        if mode=='recovery':
            assert len(driver.calls)==17 and len(provider.received)==18;assert result['terminal']=='Task complete.';assert len(provider.received[4])>len(provider.received[3]);assert 'move_short' in json.dumps(provider.received[4][-1]);assert result['action_count']==17
            assert all(sum(p.get('type')=='image_url' for p in request[-1]['content'])==1 for request in provider.received if request[-1]['role']=='user')
            assert 'do not assume rollback' in json.dumps(provider.received[4][-1]),'Measured failure feedback must reach the next model decision'
        print(json.dumps({'task_id':task_id,'budget':protocol['turn_budget'],'max_tokens':protocol['max_tokens'],'motion_mode_supported':'motion_mode' in schema['move']['properties'],'tool_calls':len(driver.calls),'api_calls':len(provider.received),'result':result},ensure_ascii=False))
if __name__=='__main__':main()
