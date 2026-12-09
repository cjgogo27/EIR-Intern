"""power_table.py - the design's arithmetic, computed before any candidate is evaluated.

MDE80(n, p_d) for the pilot sizes and discordances that matter here, plus the power to detect
small deltas at those sizes. This is what makes the guardrail a *pre-computed* threshold rather
than a post-hoc excuse.
"""
import json
import sys

sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
from power_long import mde, power

out = {"alpha": 0.05, "test": "exact two-sided McNemar", "mde80_pp": {}, "power": {}}
for n in (50, 100, 200, 400, 500, 1000):
    out["mde80_pp"][str(n)] = {}
    for pd_ in (0.08, 0.10, 0.15, 0.20, 0.25, 0.30, 0.384):
        v = mde(n, pd_)
        out["mde80_pp"][str(n)][f"{pd_:.3f}"] = None if v is None else round(v, 2)
for pd_ in (0.10, 0.15, 0.20, 0.30):
    for d in (0.03, 0.05, 0.08, 0.10, 0.15):
        out["power"][f"n100_pd{pd_:.2f}_d{100*d:.0f}pp"] = round(power(100, pd_, d), 3)

print("MDE80 (pp) by n and discordance p_d")
hdr = "| n | " + " | ".join(f"p_d={p:.3f}" for p in (0.08, 0.10, 0.15, 0.20, 0.25, 0.30, 0.384)) + " |"
print(hdr)
print("|" + "---|" * 8)
for n in (50, 100, 200, 400, 500, 1000):
    row = [f"**{n}**"]
    for pd_ in (0.08, 0.10, 0.15, 0.20, 0.25, 0.30, 0.384):
        v = out["mde80_pp"][str(n)][f"{pd_:.3f}"]
        row.append("n/a" if v is None else f"{v:.2f}")
    print("| " + " | ".join(row) + " |")
print()
print("Power at n=100 (pilot size):")
for k, v in out["power"].items():
    print(f"  {k}: {v}")
json.dump(out, open("/data2/cjtest_beat/rsi/res/power_table.json", "w"), indent=1)
