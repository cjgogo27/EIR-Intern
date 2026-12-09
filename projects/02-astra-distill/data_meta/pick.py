import json, os
D = r"E:\EIR intern\_guava_data"
recs = [json.loads(l) for l in open(D+r"\training.jsonl", encoding="utf-8") if l.strip()]
seen, out = {}, []
for r in recs:
    md = json.loads(r["metadata"]) if isinstance(r["metadata"], str) else r["metadata"]
    t = md.get("task","")
    if t not in seen and r["images"]:
        seen[t] = 1
        out.append((t, r["images"][0]))
    if len(out) >= 8: break
for t,p in out: print(p + "\t" + t)