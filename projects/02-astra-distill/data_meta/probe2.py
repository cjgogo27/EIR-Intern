import json, pathlib, collections
d = pathlib.Path(r"E:\EIR intern\_guava_data")
for name in ("summary.json","provenance.json","validation.json"):
    p=d/name
    if p.exists():
        print("="*60); print(name); print("="*60)
        print(json.dumps(json.loads(p.read_text(encoding="utf-8")), ensure_ascii=False, indent=1)[:1200])
        print()
