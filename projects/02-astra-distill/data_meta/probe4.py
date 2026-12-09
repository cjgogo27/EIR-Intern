import json, pathlib, collections
P = pathlib.Path(r"E:\EIR intern\guava\Piper_dataset_20261015\piper_parallel_scaling_v1")
eps = P/"episodes"
print("=== Piper 自采数据：逐任务统计 ===")
tot_ep=0; tot_img=0; tot_dep=0; tot_vid=0; ok=0; bad=0
rows=[]
for task in sorted(eps.iterdir()):
    if not task.is_dir(): continue
    n_ep=0
    for ep in sorted(task.iterdir()):
        if not ep.is_dir(): continue
        n_ep+=1; tot_ep+=1
        nat = ep/"native"
        ni = len(list((nat/"images").glob("*"))) if (nat/"images").exists() else 0
        nd = len(list((nat/"depths").glob("*"))) if (nat/"depths").exists() else 0
        nv = len(list((nat/"videos").glob("*.mp4"))) if (nat/"videos").exists() else 0
        tot_img+=ni; tot_dep+=nd; tot_vid+=nv
        tj = list((nat/"trajectories").glob("*.json")) if (nat/"trajectories").exists() else []
        res="?"
        if tj:
            d=json.loads(tj[0].read_text(encoding="utf-8"))
            md=d.get("metadata"); md=json.loads(md) if isinstance(md,str) else md
            res = "success" if md.get("success") else "fail"
            ok += 1 if md.get("success") else 0
            bad += 0 if md.get("success") else 1
        rows.append((task.name, ep.name, ni, nd, nv, res))
    print("  %-24s episodes=%d" % (task.name, n_ep))
print()
print("  合计: episodes=%d  images=%d  depths=%d  videos=%d  success=%d fail=%d" % (
      tot_ep, tot_img, tot_dep, tot_vid, ok, bad))
print()
print("  逐条:")
for r in rows: print("    %-24s %-4s img=%-3d dep=%-3d vid=%d  %s" % r)
print()
print("=== artifact_audits ===")
a = P/"artifact_audits"
if a.exists():
    f=list(a.glob("*"))
    print("  files:", len(f))
    for x in f[:8]: print("   ", x.name)
