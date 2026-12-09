"""make_plan.py - stratified practice allocation from the per-task dev slice.

Allocation proportional to (1 - per-task success rate), floor 10 episodes/task, 200 episodes total,
spread evenly over the 4 workers. Each worker gets every task (env is created once per task per
worker) and the states cycle 40-49.
"""
import argparse
import glob
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", required=True, help="glob of dev diag jsonl for the current policy")
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--floor", type=int, default=10)
    ap.add_argument("--n_workers", type=int, default=4)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    recs = []
    for g in args.dev.split(","):
        for p in glob.glob(g):
            recs += [json.loads(l) for l in open(p) if l.strip()]
    per = {t: [0, 0] for t in range(10)}
    for r in recs:
        per[int(r["task"])][1] += 1
        per[int(r["task"])][0] += int(r["success"])
    sr = {t: per[t][0] / max(1, per[t][1]) for t in range(10)}
    w = {t: max(0.05, 1.0 - sr[t]) for t in range(10)}
    tot = sum(w.values())
    n = {t: max(args.floor, int(round(args.n * w[t] / tot))) for t in range(10)}
    # adjust to exactly n
    while sum(n.values()) > args.n:
        t = max(n, key=lambda k: n[k])
        n[t] -= 1
    while sum(n.values()) < args.n:
        t = max(w, key=lambda k: w[k] - n[k] / max(1, args.n))
        n[t] += 1
    plans = {str(wi): [] for wi in range(args.n_workers)}
    for t in range(10):
        states = [40 + (i % 10) for i in range(n[t])]
        for i, st in enumerate(states):
            plans[str(i % args.n_workers)].append([0, t, int(st)])
    for wi in plans:
        plans[wi].sort(key=lambda x: (x[1], x[2]))
    out = {"sr": {str(k): v for k, v in sr.items()}, "alloc": {str(k): v for k, v in n.items()},
           "n": args.n, "plans": plans}
    json.dump(out, open(args.out, "w"), indent=1)
    print(json.dumps({"sr": {k: round(v, 3) for k, v in sr.items()},
                      "alloc": n, "sum": sum(n.values()),
                      "worker_sizes": {k: len(v) for k, v in plans.items()}}, indent=1))


if __name__ == "__main__":
    main()