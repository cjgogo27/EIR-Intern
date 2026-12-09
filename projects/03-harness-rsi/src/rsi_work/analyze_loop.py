"""analyze_loop.py - assemble every number the RSI verdict needs."""
import glob
import json
import os
import sys

import numpy as np

sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")
from stats_rsi import compare, load, wilson

R = "/data2/cjtest_method/rsi_loop"


def ev(tag):
    return load(sorted(glob.glob(f"{R}/res/eval_{tag}/diag_*.jsonl")))


def guard(tag):
    inc = load([f"{R}/res/guard_{tag}/inc.jsonl"])
    cand = load([f"{R}/res/guard_{tag}/cand.jsonl"])
    return compare(inc, cand)


def practice(tag_dir):
    eps = [json.loads(l) for p in glob.glob(f"{tag_dir}/episodes_w*.jsonl") for l in open(p) if l.strip()]
    trg = [json.loads(l) for p in glob.glob(f"{tag_dir}/triggers_w*.jsonl") for l in open(p) if l.strip()]
    pl = [json.loads(l) for p in glob.glob(f"{tag_dir}/params_worker*.jsonl") for l in open(p) if l.strip()]
    n_ep = len(eps); n_succ = sum(int(e["success"]) for e in eps)
    n_ver = sum(e["n_verified"] for e in eps); n_adm = sum(e["n_admitted"] for e in eps)
    n_trig = sum(e["n_triggers"] for e in eps)
    return {"episodes": n_ep, "success": n_succ, "success_rate": n_succ / max(1, n_ep),
            "triggers": n_trig, "verified": n_ver, "admitted": n_adm,
            "strict_admission_rate": n_adm / max(1, n_ver),
            "trigger_admission_rate": n_adm / max(1, n_trig),
            "params_events": pl, "per_task": {
                str(t): {"n": sum(1 for e in eps if e["task"] == t),
                         "succ": sum(int(e["success"]) for e in eps if e["task"] == t)}
                for t in range(10)}}


def main():
    out = {}
    base = load(sorted(glob.glob(f"{R}/logs/phaseA/diag_*.jsonl")))
    tags = [t for t in ["pi0", "pi1", "pi2"] if glob.glob(f"{R}/res/eval_{t}/diag_*.jsonl")]
    out["base"] = {"n": len(base), "k": int(sum(base.values())), "wilson": wilson(int(sum(base.values())), len(base))}
    for t in tags:
        d = ev(t)
        out[t] = {"n": len(d), "k": int(sum(d.values())), "wilson": wilson(int(sum(d.values())), len(d)),
                  "vs_base": compare(base, d) if base else None}
    for a, b in [("pi0", "pi1"), ("pi1", "pi2"), ("pi0", "pi2")]:
        if a in out and b in out and out[a]["n"] and out[b]["n"]:
            out[f"delta_{b}_vs_{a}"] = compare(ev(a), ev(b))
    for tag in ["r1", "r2"]:
        d = f"{R}/runs/practice_{tag}"
        if os.path.isdir(d):
            out[f"practice_{tag}"] = practice(d)
    for tag in ["r1", "r2"]:
        p = f"{R}/res/guard_{tag}"
        if os.path.isdir(p):
            out[f"guard_{tag}"] = guard(tag)
    json.dump(out, open(f"{R}/res/loop_stats.json", "w"), indent=1, default=float)
    print(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    main()