import json, collections, re, statistics

D = r"E:\EIR intern\_guava_data"
recs = [json.loads(l) for l in open(D+r"\training.jsonl", encoding="utf-8") if l.strip()]
man  = json.load(open(D+r"\manifest.json", encoding="utf-8"))
kind_by_id = {m["id"]: m["kind"] for m in man}

# --- 1. think 长度与空值 ---
think_lens, empty_think, n_asst = [], 0, 0
term = collections.Counter()
for r in recs:
    for m in r["messages"]:
        if m["role"] != "assistant": continue
        n_asst += 1
        c = m["content"]
        th = re.findall(r"<think>(.*?)</think>", c, re.S)
        for t in th:
            if not t.strip(): empty_think += 1
            think_lens.append(len(t.strip()))
        if "Task complete." in c: term["complete"] += 1
        elif "Task failed." in c: term["failed"] += 1
        else: term["tool_call"] += 1

print("=== 助手消息 ===")
print("  总数:", n_asst)
print("  think 段数:", len(think_lens), " 空 think:", empty_think)
print("  think 字符长度: min=%d max=%d 中位数=%s 均值=%.1f" % (
    min(think_lens), max(think_lens), statistics.median(think_lens), sum(think_lens)/len(think_lens)))
print("  终止分布:", dict(term))
print()

# --- 2. main vs branch ---
kb = collections.Counter(kind_by_id.get(r["id"]) for r in recs)
print("=== kind（从 manifest 关联）===", dict(kb))
print()

# --- 3. branch 轨迹里有没有失败/恢复 ---
def tool_results(r):
    """从 user 消息里抽出工具反馈文本"""
    out = []
    for m in r["messages"]:
        if m["role"] == "user" and "<image>" in m["content"]:
            out.append(m["content"])
    return out

branches = [r for r in recs if kind_by_id.get(r["id"]) == "branch"]
mains    = [r for r in recs if kind_by_id.get(r["id"]) == "main"]
print("=== branch vs main ===")
for name, grp in (("main", mains), ("branch", branches)):
    misses = sum(1 for r in grp if any(("closed" in u and "grasp" in u.lower()) or "did not grasp" in u.lower()
                                       or "no object" in u.lower() or "missed" in u.lower() for u in tool_results(r)))
    drops  = sum(1 for r in grp if any("slip" in u.lower() or "drop" in u.lower() for u in tool_results(r)))
    tn = [len(r["messages"]) for r in grp]
    print("  %-7s n=%-5d 提到抓空/未抓住=%-4d 提到滑落/掉落=%-4d  消息数中位数=%s" % (
        name, len(grp), misses, drops, statistics.median(tn)))
print()

# --- 4. 抽一条 branch 轨迹看失败恢复 ---
print("=== 一条 branch 轨迹的完整对话（截断每条 260 字符）===")
b = branches[0]
print("id:", b["id"], " 消息数:", len(b["messages"]), " 图片数:", len(b["images"]))
for i, m in enumerate(b["messages"]):
    c = m["content"]
    if m["role"] == "system":
        print("  [%d] system (len=%d)" % (i, len(c))); continue
    c1 = c.replace("\n", " | ")
    print("  [%d] %-9s %s" % (i, m["role"], c1[:260] + ("..." if len(c1) > 260 else "")))