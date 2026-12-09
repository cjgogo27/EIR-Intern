"""final_analysis.py - assemble the round table, data accounting and the final claim."""
import glob
import json
import os
import sys

import numpy as np

sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")
from stats_rsi import compare, load, wilson

R = "/data2/cjtest_method/rsi_loop"


def dev(tag):
    return load(sorted(glob.glob(f"{R}/res/dev_{tag}/diag_*.jsonl")))


def pro(tag):
    return load(sorted(glob.glob(f"{R}/res/eval_pro_{tag}/diag_*.jsonl")))


def practice(tag):
    d = f"{R}/runs/practice_{tag}"
    if not os.path.isdir(d):
        return None
    eps = [json.loads(l) for p in glob.glob(f"{d}/episodes_w*.jsonl") for l in open(p) if l.strip()]
    trg = [json.loads(l) for p in glob.glob(f"{d}/triggers_w*.jsonl") for l in open(p) if l.strip()]
    n_ep = len(eps); n_succ = sum(int(e["success"]) for e in eps)
    ver = sum(e["n_verified"] for e in eps); adm = sum(e["n_admitted"] for e in eps)
    val = sum(e["n_valid"] for e in eps)
    return {"episodes": n_ep, "success": n_succ, "success_rate": n_succ / max(1, n_ep),
            "triggers": sum(e["n_triggers"] for e in eps), "verified": ver, "admitted": adm,
            "strict_rate": adm / max(1, ver), "validity_rate": val / max(1, 4 * ver),
            "env_steps": sum(e["n_env_steps"] for e in eps)}


def main():
    out = {}
    base = load(sorted(glob.glob(f"{R}/logs/phaseA/diag_*.jsonl")))
    n = len(base); k = int(sum(base.values()))
    out["phaseA_base"] = {"n": n, "k": k, "rate": k / max(1, n), "wilson": wilson(k, n)}
    tags = [t for t in ["r0", "r1", "r2", "r3"] if glob.glob(f"{R}/res/dev_{t}/diag_*.jsonl")]
    prev = None
    out["rounds"] = []
    cum = 0
    for i, t in enumerate(tags):
        d = dev(t)
        kk = int(sum(d.values()))
        row = {"round": i, "tag": t, "n_dev": len(d), "dev_k": kk,
               "dev_rate": kk / max(1, len(d)), "dev_wilson": wilson(kk, len(d))}
        if prev is not None:
            row["dev_delta_vs_prev"] = compare(prev, d)
        p = practice(t) if t != "r0" else None
        if p:
            cum += p["admitted"]
            row["practice"] = p
            row["cum_corrections"] = cum
        g = f"{R}/res/guard_{t}"
        if os.path.isdir(g):
            inc = load([f"{g}/inc.jsonl"]); cand = load([f"{g}/cand.jsonl"])
            row["guard"] = compare(inc, cand)
        out["rounds"].append(row)
        prev = d
    for t in ["final", "pi0"]:
        if glob.glob(f"{R}/res/eval_pro_{t}/diag_*.jsonl"):
            d = pro(t); kk = int(sum(d.values()))
            out[f"pro_{t}"] = {"n": len(d), "k": kk, "rate": kk / max(1, len(d)),
                               "wilson": wilson(kk, len(d)), "vs_base": compare(base, d)}
    for t in ["r0", "r1", "r2", "r3"]:
        if glob.glob(f"{R}/res/eval_pro_{t}/diag_*.jsonl"):
            d = pro(t); kk = int(sum(d.values()))
            out[f"pro_{t}"] = {"n": len(d), "k": kk, "rate": kk / max(1, len(d)),
                               "wilson": wilson(kk, len(d)), "vs_base": compare(base, d)}
    json.dump(out, open(f"{R}/res/FINAL_STATS.json", "w"), indent=1, default=float)
    print(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    main()