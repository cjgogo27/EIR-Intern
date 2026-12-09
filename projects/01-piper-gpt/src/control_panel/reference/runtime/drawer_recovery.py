"""Piper drawer-specific recovery intervention; never changes the success criterion.

An articulated drawer cannot use a free-object translation. Reopen its real slide
joint after a retraction move, within the original joint limits. This is a
declared task adaptation, not a claim of an unchanged official branch taxonomy.
"""
from dataclasses import dataclass,field
import numpy as np
from guava.collection.perturbation import SetObjectPose

@dataclass
class ReopenDrawer(SetObjectPose):
    joint_name:str='cabinet_top_level'
    opening_distance:float=.07
    applied:bool=field(default=False,init=False)
    before:float|None=field(default=None,init=False)
    after:float|None=field(default=None,init=False)
    def apply_to_sim(self,env):
        sim=env.rob.sim;m=sim.model;d=sim.data
        jid=m.joint_name2id(self.joint_name)
        if int(m.jnt_type[jid])!=2:raise ValueError('Drawer must have a slide joint')
        q=int(m.jnt_qposadr[jid]);v=int(m.jnt_dofadr[jid]);self.before=float(d.qpos[q])
        if not env.rob._check_success():raise ValueError('Drawer not closed before reopening; no recovery fault introduced')
        lo,hi=map(float,m.jnt_range[jid]);self.after=max(lo,min(hi,self.before-self.opening_distance))
        if self.before-self.after<.07-1e-6:raise ValueError('Insufficient permitted slide travel for the declared disturbance')
        d.qpos[q]=self.after;d.qvel[v]=0;sim.forward()
        self.applied=not bool(env.rob._check_success())
        if not self.applied:raise ValueError('Drawer disturbance did not reverse task success')
    @property
    def detail(self):return f'Drawer reopened along {self.joint_name}; measured {self.before} -> {self.after}; requested travel {self.opening_distance} m'

def eligible(ck):
    return ck.tool_name=='home_pose' and ck.turn_idx>4 and bool(ck.snapshot) and 'cabinet_top_level' in ck.snapshot.get('xml','')

def install():
    from guava.collection import branch
    previous=branch.make_branch_specs
    def make(vocab,aliases=None):
        specs=previous(vocab,aliases)
        specs['drawer_reopened_after_push']=branch.BranchSpec(
            name='drawer_reopened_after_push',trigger_actions=['home_pose'],trigger_condition=eligible,
            make_perturbation=lambda ck:ReopenDrawer(object_name='drawer',opening_distance=float(np.random.uniform(.07,.14))),hook_timing='post')
        return specs
    branch.make_branch_specs=make
