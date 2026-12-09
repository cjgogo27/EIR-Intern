"""plan_from_proposal.py - turn a policy's proposed distribution into per-worker episode plans."""
import argparse
import json
import math

import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proposal", required=True)
    ap.add_argument("--n", type=int, default=0, help="override episode count")
    ap.add_argument("--n_workers", type=int, default=4)
    ap.add_argument("--floor", type=int, default=8)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    P = json.load(open(args.proposal))
    n = args.n or int(P.get("n_episodes_next", 400))
    w = {int(k): float(v) for k, v in P["task_weights"].items()}
    pool = [int(s) for s in P.get("state_pool", list(range(40, 50)))]
    tot = sum(w.values())
    alloc = {t: max(args.floor, int(round(n * w[t] / tot))) for t in range(10)}
    while sum(alloc.values()) > n:
        t = max(alloc, key=lambda k: alloc[k]); alloc[t] -= 1
    while sum(alloc.values()) < n:
        t = max(w, key=lambda k: w[k] - alloc[k] / max(1, n)); alloc[t] += 1
    plans = {str(wi): [] for wi in range(args.n_workers)}
    for t in range(10):
        for i in range(alloc[t]):
            st = pool[i % len(pool)]
            plans[str(i % args.n_workers)].append([i // len(pool), t, int(st)])
    for wi in plans:
        plans[wi].sort(key=lambda x: (x[1], x[2]))
    out = {"proposal_round": P.get("round"), "source": args.proposal, "n": n,
           "alloc": {str(k): v for k, v in alloc.items()}, "state_pool": pool,
           "sigma_scale": P.get("sigma_scale", 1.0), "plans": plans}
    json.dump(out, open(args.out, "w"), indent=1)
    print(json.dumps({"n": n, "alloc": alloc, "sum": sum(alloc.values()),
                      "worker_sizes": {k: len(v) for k, v in plans.items()}}, indent=1))


if __name__ == "__main__":
    main()