"""replicate.py - does a pilot win survive on the states the pilot did not use?

A candidate is evaluated on two disjoint grids:
  P = states 40-49 (n=100)  the pilot, where it was selected
  R = states 0-39  (n=400)  disjoint from P, never used for the decision
and the two are joined into F = P + R = states 0-49 (n=500), the published protocol.

Pre-registered replication rule (VALIDATION.md §3): the promotion replicates iff on R the paired
delta against the champion is > 0 with exact McNemar p < 0.05 (the champion's own promotion bar).
The shrinkage ratios delta_R/delta_P and delta_F/delta_P are reported alongside, because a noise
promotion shows shrinkage toward 0 while a real effect does not.
"""
import argparse
import glob
import json
import os
import sys

import numpy as np
from scipy.stats import binomtest

sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
from power_long import mde, wilson  # noqa: E402

RNG = 12345


def load(pattern):
    recs = {}
    for f in sorted(glob.glob(pattern)):
        for line in open(f):
            line = line.strip()
            if line:
                r = json.loads(line)
                recs[(int(r["task_id"]), int(r["episode_idx"]))] = r
    return recs


def load_base(path):
    d = json.load(open(path))["base_succ"]
    return {tuple(int(x) for x in k.split(",")): bool(v) for k, v in d.items()}


def stats(keys, ref, cand):
    n = len(keys)
    r = np.array([bool(ref[k]) for k in keys])
    c = np.array([bool(cand[k]) for k in keys])
    nb, na = int(r.sum()), int(c.sum())
    b = int(np.sum(~r & c))
    cc = int(np.sum(r & ~c))
    m = b + cc
    p = 1.0 if m == 0 else float(min(1.0, binomtest(b, m, 0.5).pvalue))
    rng = np.random.default_rng(RNG)
    d = c.astype(float) - r.astype(float)
    idx = rng.integers(0, n, size=(10000, n))
    boot = d[idx].mean(axis=1) * 100.0
    lo, hi = float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))
    pd_ = m / n if n else float("nan")
    return {"n": n, "champ": nb, "cand": na,
            "champ_rate": 100.0 * nb / n, "cand_rate": 100.0 * na / n,
            "cand_wilson": [100 * x for x in wilson(na, n)],
            "delta_pp": 100.0 * (na - nb) / n, "b": b, "c": cc, "mcnemar_p": p,
            "ci_pp": [lo, hi], "discordance": pd_,
            "mde80_pp": (mde(n, pd_) if 0.0 < pd_ < 1.0 else None),
            "signif_pos": bool(na > nb and p < 0.05)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True)
    ap.add_argument("--pilot_glob", required=True)
    ap.add_argument("--rep_glob", required=True)
    ap.add_argument("--champ_pilot_glob", default="/data2/cjtest_beat/rsi/logs/diag_champ25k__t*.jsonl")
    ap.add_argument("--champ_arch_glob", default="/data2/cjtest_beat/rsi/logs/diag_champ25k_arch__t*.jsonl")
    ap.add_argument("--base_json", default="/data2/cjtest_beat/oft/res/base_archive.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--stats_pilot", default="")
    args = ap.parse_args()

    P = load(args.pilot_glob)
    Rg = load(args.rep_glob)
    CP = load(args.champ_pilot_glob)
    CA = load(args.champ_arch_glob)
    base = load_base(args.base_json)
    ck = {(int(r["task_id"]), int(r["episode_idx"])): bool(r["success"]) for r in CA.values()}

    pkeys = sorted([k for k in P if 40 <= k[1] < 50 and k in CP])
    rkeys = sorted([k for k in Rg if 0 <= k[1] < 40 and k in ck])
    fkeys = pkeys + rkeys

    out = {"id": args.id,
           "P": stats(pkeys, {k: CP[k]["success"] for k in pkeys}, {k: P[k]["success"] for k in pkeys}),
           "R": stats(rkeys, ck, {k: Rg[k]["success"] for k in rkeys}),
           "PR": stats(fkeys, ck, {k: (P[k]["success"] if k in P else Rg[k]["success"]) for k in fkeys}),
           "vs_baseline_R": stats(rkeys, base, {k: Rg[k]["success"] for k in rkeys})}
    if args.stats_pilot and os.path.exists(args.stats_pilot):
        sp = json.load(open(args.stats_pilot))
        out["pilot_decision"] = {"delta_pp": sp["vs_champion"]["delta_pp"],
                                 "PROMOTE": sp["PROMOTE"], "PROMOTE_NAIVE": sp["PROMOTE_NAIVE"],
                                 "mde80_pp": sp["mde80_pp"], "reasons": sp["reasons"]}
    dP, dR, dF = out["P"]["delta_pp"], out["R"]["delta_pp"], out["PR"]["delta_pp"]
    out["replicated"] = bool(out["R"]["signif_pos"])
    out["shrinkage_R_over_P"] = (dR / dP) if dP not in (0.0,) else None
    out["shrinkage_PR_over_P"] = (dF / dP) if dP not in (0.0,) else None
    json.dump(out, open(args.out, "w"), indent=1)

    print(f"== {args.id}: pilot win vs its survival on the states the pilot never used")
    for g in ("P", "R", "PR"):
        s = out[g]
        print(f"  {g} n={s['n']:3d}  champ {s['champ']:3d} ({s['champ_rate']:.1f}%)  "
              f"cand {s['cand']:3d} ({s['cand_rate']:.1f}%)  delta {s['delta_pp']:+.2f} pp  "
              f"b/c {s['b']}/{s['c']}  p={s['mcnemar_p']:.4g}  "
              f"CI [{s['ci_pp'][0]:+.2f}, {s['ci_pp'][1]:+.2f}]  "
              f"MDE80={'n/a' if s['mde80_pp'] is None else round(s['mde80_pp'], 2)}")
    print(f"  replicated(R, p<0.05 & delta>0) = {out['replicated']}   "
          f"shrinkage R/P = {out['shrinkage_R_over_P']}  PR/P = {out['shrinkage_PR_over_P']}")
    print(f"  wrote {args.out}")


if __name__ == "__main__":
    main()
