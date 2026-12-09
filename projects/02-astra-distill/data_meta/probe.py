import json, pathlib
p = pathlib.Path(r"E:\EIR intern\_guava_data\training.jsonl")
n=0; first=None; tasks={}
with p.open(encoding="utf-8") as f:
    for line in f:
        line=line.strip()
        if not line: continue
        n+=1
        if first is None: first=json.loads(line)
print("  行数(记录数):", n)
print("  顶层键:", list(first.keys()))
print("  id:", first.get("id"))
ms = first.get("messages") or []
print("  messages:", len(ms), " roles:", [m.get("role") for m in ms][:6], "...")
print("  images:", len(first.get("images") or []))
print("  tools:", len(first.get("tools") or []))
a=[m for m in ms if m.get("role")=="assistant"][:1]
if a: print("  第1条 assistant 键:", list(a[0].keys()))
