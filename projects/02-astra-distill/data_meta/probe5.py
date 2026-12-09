import pathlib, collections, json
roots = {
 "stage3_visual_lane": r"E:\CVPR\reason_step_rft_20261101\stage3_visual_lane_20261103",
 "whale_robot":        r"E:\CVPR\reason_step_rft_20261101\whale_robot_20261104",
 "evidence_final":     r"E:\CVPR\table_completion_20261101\evidence_final",
 "verified_cases":     r"E:\CVPR\cvpr2027_comparison_v4_20261108\verified_cases",
}
for name, r in roots.items():
    p = pathlib.Path(r)
    if not p.exists(): continue
    eps = list(p.rglob("episodes"))
    # 统计 episodes 下的叶目录
    leaf=set()
    for e in eps:
        for sub in e.rglob("*"):
            if sub.is_dir() and (sub/"physical_state.jsonl.gz").exists():
                leaf.add(sub)
    ps = list(p.rglob("physical_state.jsonl.gz"))
    traj = list(p.rglob("trajectories/*.json"))
    imgs = list(p.rglob("images/*.png"))
    mp4  = list(p.rglob("*.mp4"))
    print("%-22s episodes_leaf=%-4d phys=%-4d traj=%-4d png=%-5d mp4=%d" % (name, len(leaf), len(ps), len(traj), len(imgs), len(mp4)))
    # 任务名分布
    tasks = collections.Counter()
    for d in leaf:
        # 取相对 episodes 的路径第一段
        parts = d.parts
        for i,x in enumerate(parts):
            if x=="episodes" and i+2 < len(parts):
                tasks[parts[i+1]] += 1; break
    if tasks: print("    任务分布:", dict(tasks.most_common(10)))
