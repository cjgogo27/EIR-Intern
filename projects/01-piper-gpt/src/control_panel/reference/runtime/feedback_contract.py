"""Public-evidence-only teacher guidance; no audit results or simulator truth."""
GUIDANCE='''
Evidence-grounded execution: Base each action explanation on the current image and actual tool feedback. Describe intended actions as plans. A move_short, IK rejection or failed grasp does not reveal its cause: do not assert a collision, occlusion or exact obstructing object unless it is observable. Stop repeating a blocked descent; use existing tools to retreat with clearance and reacquire the target before a different approach. Use the reported motion_mode and grasp-center/TCP semantics consistently.
After closing, verify the intended object follows during a modest lift before transporting. An object disappearing behind the arm is not proof of holding it. A release command or an open gripper alone is not proof of final placement. Use the returned observations to check actual task progress. If the evidence remains ambiguous, state uncertainty rather than claiming visible success. Do not treat a failed tool call as achieved movement. Do not invent unobserved actions or feedback.
For all-red-objects, identify the tomato and red can separately from their current visible instances; exclude potato and pear, and do not keep targeting an already placed object. For apple/juice ordering, verify both objects are on the table and released in the requested order; upright placement is not a requirement. For the drawer, verify the drawer is closed, not just that the pushing move arrived. Reserve the terminal decision within the official budget, and output Task complete. only when the observed result supports it; otherwise report Task failed. No compulsory home_pose or additional actions are imposed by this guidance.
'''
def install():
    from guava.collection import rollout
    previous=rollout.configure_context
    def configured(*args,**kwargs):
        v=list(previous(*args,**kwargs));v[2]+='\n'+GUIDANCE
        return tuple(v)
    rollout.configure_context=configured
