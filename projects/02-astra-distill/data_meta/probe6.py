import pathlib, json, collections
for name, root in [
  ("cvpr2027_comparison_v5_20261108", r"E:\CVPR\cvpr2027_comparison_v5_20261108"),
  ("reason_step_rft_20261101",        r"E:\CVPR\reason_step_rft_20261101"),
]:
    p = pathlib.Path(root)
    js = [x for x in p.rglob("*.json") if x.parent.name=="trajectories"]
    print("="*66); print(name, "| 轨迹 JSON:", len(js)); print("="*66)
    tasks=collections.Counter(); succ=0; nimg=0; bad=0
    for f in js:
        try:
            d=json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            bad+=1; continue
        md=d.get("metadata"); md=json.loads(md) if isinstance(md,str) else (md or {})
        t=md.get("task") or "?"
        tasks[t[:46]]+=1
        if md.get("success"): succ+=1
        nimg += len(d.get("images") or [])
    print("  成功: %d/%d   图片合计: %d   解析失败: %d" % (succ, len(js), nimg, bad))
    for t,c in tasks.most_common(8): print("    %3d  %s" % (c,t))
    print()
