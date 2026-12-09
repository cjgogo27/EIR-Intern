#!/usr/bin/env python
"""power_long.py - exact paired (McNemar) power for LIBERO-Long.

Everything here is a property of the DESIGN, computed before any arm is run. The only
empirical input is the discordance rate p_d = P(base success != arm success), which is
quoted over a grid a priori and then replaced by the measured value from the first 100
paired episodes before the main run.

McNemar exact test: condition on the m discordant pairs, b of which favour the arm.
Under H0, b ~ Bin(m, 1/2). Two-sided exact p-value = 2*min(P(X<=b), P(X>=b)), capped at 1.
Effect size on the suite success rate: delta = (b - c)/n = p_d*(2q - 1), q = P(arm wins | discordant).
"""
import json
import sys

import numpy as np
from scipy.stats import binom

ALPHA = 0.05


def reject_mask(m, alpha=ALPHA):
    """Boolean mask over b=0..m: exact two-sided binomial test of b ~ Bin(m, 1/2) rejects H0."""
    b = np.arange(m + 1)
    cdf = binom.cdf(b, m, 0.5)
    sf = binom.sf(b - 1, m, 0.5)
    pval = np.minimum(1.0, 2.0 * np.minimum(cdf, sf))
    return pval <= alpha


_region_cache = {}


def power(n, p_d, delta, alpha=ALPHA):
    """Exact power of the two-sided McNemar test for paired n, discordance p_d, effect delta (fraction).

    delta = p_d * (2q - 1)  =>  q = P(arm wins | discordant).
    b | m ~ Bin(m, q);  m ~ Bin(n, p_d).
    """
    if p_d <= 0:
        return 0.0
    q = 0.5 * (1.0 + delta / p_d)
    if not (0.0 < q < 1.0):
        return 0.0
    tot = 0.0
    for m in range(1, n + 1):
        pm = binom.pmf(m, n, p_d)
        if pm < 1e-12:
            continue
        key = (m, alpha)
        rej = _region_cache.get(key)
        if rej is None:
            rej = reject_mask(m, alpha)
            _region_cache[key] = rej
        p_rej = float((binom.pmf(np.arange(m + 1), m, q) * rej).sum())
        tot += pm * p_rej
    return float(tot)


def mde(n, p_d, target=0.80, alpha=ALPHA):
    """Smallest |delta| (in pp) reaching `target` power, by bisection."""
    hi = 0.999 * p_d
    if power(n, p_d, hi, alpha) < target:
        return None
    a, b = 0.0, hi
    for _ in range(40):
        mid = 0.5 * (a + b)
        if power(n, p_d, mid, alpha) >= target:
            b = mid
        else:
            a = mid
    return 100.0 * b


def wilson(k, n, z=1.959963984540054):
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def main():
    grid_n = [100, 250, 500, 1000]
    grid_pd = [0.05, 0.075, 0.10, 0.15, 0.20, 0.25]
    out = {"alpha": ALPHA, "test": "exact two-sided McNemar", "mde_pp": {}}
    for n in grid_n:
        out["mde_pp"][str(n)] = {}
        for pd_ in grid_pd:
            out["mde_pp"][str(n)][f"{pd_:.3f}"] = mde(n, pd_)
    out["power_at_delta"] = {}
    for pd_ in (0.10, 0.15, 0.20):
        for d in (0.019, 0.026, 0.05, 0.10):
            for n in grid_n:
                out["power_at_delta"][f"n{n}_pd{pd_:.2f}_d{100*d:.1f}pp"] = power(n, pd_, d)
    print(json.dumps(out, indent=1))
    lines = ["| paired n | " + " | ".join(f"p_d={p:.3f}" for p in grid_pd) + " |",
             "|" + "---|" * (len(grid_pd) + 1)]
    for n in grid_n:
        row = [f"**{n}**"]
        for p in grid_pd:
            v = out["mde_pp"][str(n)][f"{p:.3f}"]
            row.append("n/a" if v is None else f"{v:.2f} pp")
        lines.append("| " + " | ".join(row) + " |")
    print("\n".join(lines))
    with open(sys.argv[1] if len(sys.argv) > 1 else "power_long.json", "w") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
