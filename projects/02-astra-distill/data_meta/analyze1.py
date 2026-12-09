import json, collections, re, statistics

P = r"E:\EIR intern\_guava_data\training.jsonl"
recs = []
with open(P, encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if line:
            recs.append(json.loads(line))

print("总记录数:", len(recs))
print()

# ---- metadata ----
succ = collections.Counter()
kind = collections.Counter()
turns = []
tools = collections.Counter()
tasks = collections.Counter()
ntools = []
for r in recs:
    md = r.get("metadata")
    if isinstance(md, str):
        try: md = json.loads(md)
        except Exception: md = {}
    md = md or {}
    succ[md.get("success")] += 1
    kind[md.get("kind")] += 1
    if isinstance(md.get("turns_used"), int): turns.append(md["turns_used"])
    for t in (md.get("tools_used") or []): tools[t] += 1
    if md.get("tools_used") is not None: ntools.append(len(md["tools_used"]))
    tasks[md.get("task")] += 1

print("=== metadata.success ===")
for k,v in succ.most_common(): print("  %-8s %d" % (k, v))
print("=== metadata.kind ===")
for k,v in kind.most_common(): print("  %-8s %d" % (k, v))
print()
if turns:
    print("=== turns_used ===")
    print("  记录数=%d  min=%d  max=%d  中位数=%s  均值=%.2f" % (
        len(turns), min(turns), max(turns), statistics.median(turns), sum(turns)/len(turns)))
    print("  分布:", dict(sorted(collections.Counter(turns).items())))
print()
print("=== tools_used 总调用次数 ===")
for k,v in tools.most_common(): print("  %-18s %d" % (k, v))
print()
if ntools:
    print("=== 每 episode 工具数 ===")
    print("  min=%d max=%d 中位数=%s 均值=%.2f" % (min(ntools), max(ntools), statistics.median(ntools), sum(ntools)/len(ntools)))
print()
print("=== 任务分布（metadata.task）top 20 ===")
for k,v in tasks.most_common(20): print("  %-46s %d" % (str(k)[:46], v))