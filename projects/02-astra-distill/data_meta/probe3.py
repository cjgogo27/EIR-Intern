import json, pathlib, collections
p = pathlib.Path(r"E:\EIR intern\_guava_data\training.jsonl")
first=None
with p.open(encoding="utf-8") as f:
    for line in f:
        if line.strip(): first=json.loads(line); break
imgs = first["images"]
print("  第1条记录的 images 字段示例:")
for x in imgs[:4]: print("    ", x)
pref = collections.Counter(str(x).split("/")[0] if not str(x).startswith(("http","/")) else "/ABS" for x in imgs)
print("  该条路径前缀分布:", dict(pref))
