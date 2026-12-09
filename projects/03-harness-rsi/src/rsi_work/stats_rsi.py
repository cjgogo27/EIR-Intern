"""stats_rsi.py - paired statistics for the RSI report (Wilson, exact McNemar, paired bootstrap)."""
import argparse
import glob
import json
import math
from collections import defaultdict

import numpy as np


def wilson(k, n, z=1.959963984540054):
    if n == 0:
        return (0.0, 0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (p, (c - h) / d, (c + h) / d)


def binom_two_sided(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) * (0.5 ** n)
    return min(1.0, 2.0 * tail)


def load(paths):
    d = {}
    for p in paths:
        for line in open(p):
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            key = (r.get("suite", ""), int(r["task"]), int(r.get("state", r.get("episode_idx", 0))))
            d[key] = int(bool(r["success"]))
    return d


def compare(a, b, n_boot=10000, seed=0):
    keys = sorted(set(a) & set(b))
    x = np.array([a[k] for k in keys], dtype=int)
    y = np.array([b[k] for k in keys], dtype=int)
    n = len(keys)
    if n == 0:
        return {"n": 0}
    bb = int(((x == 0) & (y == 1)).sum())
    cc = int(((x == 1) & (y == 0)).sum())
    pa, pb = float(x.mean()), float(y.mean())
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    dif = (y[idx] - x[idx]).mean(axis=1)
    lo, hi = np.percentile(dif, [2.5, 97.5])
    return {"n": n, "a_rate": pa, "b_rate": pb, "delta_pp": 100 * (pb - pa),
            "b": bb, "c": cc, "p_mcnemar": binom_two_sided(bb, cc),
            "ci_pp": [100 * float(lo), 100 * float(hi)],
            "a_wilson": wilson(int(x.sum()), n), "b_wilson": wilson(int(y.sum()), n)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", nargs="+", required=True)
    ap.add_argument("--b", nargs="+", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    import glob as _g
    a = load([f for g in args.a for f in _g.glob(g)])
    b = load([f for g in args.b for f in _g.glob(g)])
    res = compare(a, b)
    print(json.dumps(res, indent=1, default=float))
    if args.out:
        json.dump(res, open(args.out, "w"), indent=1, default=float)