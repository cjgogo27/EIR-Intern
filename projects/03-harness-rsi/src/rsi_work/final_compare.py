"""final_compare.py - paired Phase-A base vs the rolled-back final policy on PRO-600."""
import glob
import json
import sys

sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")
from stats_rsi import compare, load, wilson

R = "/data2/cjtest_method/rsi_loop"
base = load(sorted(glob.glob(f"{R}/logs/phaseA/diag_*.jsonl")))
fin = load(sorted(glob.glob(f"{R}/res/eval_final/diag_*.jsonl")))
n = len(fin); k = int(sum(fin.values()))
out = {"base": {"n": len(base), "k": int(sum(base.values())),
                "rate": sum(base.values()) / max(1, len(base)),
                "wilson": wilson(int(sum(base.values())), len(base))},
       "final_pi0": {"n": n, "k": k, "rate": k / max(1, n), "wilson": wilson(k, n)},
       "paired": compare(base, fin)}
by = {}
for s in ["libero_10_lan", "libero_10_object", "libero_10_swap", "libero_10_task"]:
    bs = {k2: v for k2, v in base.items() if k2[0] == s}
    fs = {k2: v for k2, v in fin.items() if k2[0] == s}
    if bs and fs:
        by[s] = {"base": sum(bs.values()) / len(bs), "final": sum(fs.values()) / len(fs),
                 "n": len(fs), "k": int(sum(fs.values())), "paired": compare(bs, fs)}
out["per_suite"] = by
json.dump(out, open(f"{R}/res/FINAL_STATS.json", "w"), indent=1, default=float)
print(json.dumps(out, indent=1, default=float))