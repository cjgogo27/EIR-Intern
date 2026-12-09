"""analyze_phaseA.py - Phase A base rate: overall, per-suite, per-task, Wilson CIs."""
import glob
import json
import sys
sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")
from stats_rsi import wilson

SUITES = ["libero_10_lan", "libero_10_object", "libero_10_swap", "libero_10_task"]


def main(root="/data2/cjtest_method/rsi_loop/logs/phaseA"):
    recs = []
    for s in SUITES:
        p = f"{root}/diag_{s}.jsonl"
        for line in open(p):
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            r["suite"] = s
            recs.append(r)
    n = len(recs); k = sum(int(r["success"]) for r in recs)
    out = {"n": n, "k": k, "rate": k / max(1, n), "wilson": wilson(k, n), "per_suite": {}, "per_task": {}}
    for s in SUITES:
        rs = [r for r in recs if r["suite"] == s]
        kk = sum(int(r["success"]) for r in rs)
        out["per_suite"][s] = {"n": len(rs), "k": kk, "rate": kk / max(1, len(rs)),
                               "wilson": wilson(kk, len(rs))}
    for t in range(10):
        rs = [r for r in recs if r["task_id"] == t]
        kk = sum(int(r["success"]) for r in rs)
        out["per_task"][t] = {"n": len(rs), "k": kk, "rate": kk / max(1, len(rs)),
                              "wilson": wilson(kk, len(rs))}
    txt = [f"# Phase A base rate: {k}/{n} = {100*k/max(1,n):.2f}%  Wilson [{100*out['wilson'][1]:.2f}, {100*out['wilson'][2]:.2f}]", "",
           "| suite | n | k | rate | Wilson 95% |", "|---|---|---|---|---|"]
    for s, d in out["per_suite"].items():
        txt.append(f"| {s} | {d['n']} | {d['k']} | {100*d['rate']:.2f}% | [{100*d['wilson'][1]:.2f}, {100*d['wilson'][2]:.2f}] |")
    txt += ["", "| task | n | k | rate | Wilson 95% |", "|---|---|---|---|---|"]
    for t, d in out["per_task"].items():
        txt.append(f"| {t} | {d['n']} | {d['k']} | {100*d['rate']:.2f}% | [{100*d['wilson'][1]:.2f}, {100*d['wilson'][2]:.2f}] |")
    open(f"{root}/PHASE_A_TABLE.md", "w").write("\n".join(txt) + "\n")
    json.dump(out, open(f"{root}/phaseA_stats.json", "w"), indent=1)
    print("\n".join(txt))


if __name__ == "__main__":
    main()