"""Explicit station policy; never changes frozen collector or native limits."""
PROFILES={
    'strict':{'observed_collision_blocking':True,'fixed_workspace_blocking':True,'extra_table_margin':True},
    'collector_relaxed':{'observed_collision_blocking':False,'fixed_workspace_blocking':False,'extra_table_margin':False},
    'show_harness':{'observed_collision_blocking':False,'fixed_workspace_blocking':False,'extra_table_margin':False},
}

def policy(config):
    name=config.get('execution_profile','strict')
    if name not in PROFILES:raise ValueError('Unknown station execution profile: '+str(name))
    return {'name':name,**PROFILES[name]}

def summary(config):
    p=policy(config)
    p['description']='放宽模式：点云/目标盒碰撞仅记录，取消额外固定工作空间框和桌面附加净空；保留桌面防穿透、原生关节限位、急停、故障及真实反馈检查。' if p['name']=='collector_relaxed' else '严格模式：点云、固定工作空间和桌面附加净空均阻断。'
    return p
