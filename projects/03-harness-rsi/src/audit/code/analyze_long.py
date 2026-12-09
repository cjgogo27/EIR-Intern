"""analyze_long.py - all paired statistics for the LIBERO-Long experiment.

Usage:
  analyze_long.py --dir /data2/cjtest_beat/long/logs [--arms vote reanchor] [--tasks 0 1] [--out PREFIX]

Pairs episodes by (task_id, episode_idx) - the deterministic initial state - and never compares
two independent proportions. Reports, per arm and per task:
  * success rate + Wilson 95 % CI
  * exact two-sided McNemar (b = base fail & arm success, c = base success & arm fail)
  * paired bootstrap 95 % CI on the delta (percentile, 10 000 resamples, fixed seed)
  * discordance p_d, and the exact-McNemar MDE at the observed n and p_d
"""
import argparse
import glob
import json
import os
import sys

import numpy as np
from scipy.stats import binomtest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from power_long import mde, wilson  # noqa: E402

RNG_SEED = 12345


def load(pattern):
    recs = {}
    dup = []
    for f in sorted(glob.glob(pattern)):
        with open(f) as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                k = (int(r["task_id"]), int(r["episode_idx"]))
                if k in recs:
                    dup.append(k)
                recs[k] = r
    return recs, dup


def vectorize(base, arm, tasks=None):
    keys = sorted(set(base) & set(arm))
    if tasks is not None:
        keys = [k for k in keys if k[0] in tasks]
    b = np.array([bool(base[k]["success"]) for k in keys], dtype=bool)
    a = np.array([bool(arm[k]["success"]) for k in keys], dtype=bool)
    return keys, b, a


def mcnemar(b, a):
    disc_b = int(np.sum(~b & a))   # base fail -> arm success  (b)
    disc_c = int(np.sum(b & ~a))   # base success -> arm fail  (c)
    m = disc_b + disc_c
    if m == 0:
        return disc_b, disc_c, 1.0
    p = binomtest(disc_b, m, 0.5).pvalue
    return disc_b, disc_c, float(min(1.0, p))


def boot_delta(b, a, n_boot=10000, seed=RNG_SEED):
    rng = np.random.default_rng(seed)
    n = len(b)
    d = (a.astype(float) - b.astype(float))
    idx = rng.integers(0, n, size=(n_boot, n))
    deltas = d[idx].mean(axis=1) * 100.0
    return float(np.percentile(deltas, 2.5)), float(np.percentile(deltas, 97.5))


def summarize(keys, b, a, label):
    n = len(b)
    nb, na = int(b.sum()), int(a.sum())
    db, dc, p = mcnemar(b, a)
    lo, hi = boot_delta(b, a)
    pd_ = (db + dc) / n if n else float("nan")
    mde_pp = mde(n, pd_) if 0 < pd_ < 1 else None
    rb, ra = wilson(nb, n), wilson(na, n)
    return {
        "label": label, "n": n,
        "base": nb, "base_rate": 100.0 * nb / n, "base_wilson": [100 * x for x in rb],
        "arm": na, "arm_rate": 100.0 * na / n, "arm_wilson": [100 * x for x in ra],
        "delta_pp": 100.0 * (na - nb) / n,
        "b_base_fail_arm_success": db, "c_base_success_arm_fail": dc,
        "mcnemar_p": p, "boot_ci_pp": [lo, hi],
        "discordance": pd_, "mde80_pp": mde_pp,
    }


def fmt(row):
    return (f"n={row['n']:4d}  base {row['base']:3d}/{row['n']}={row['base_rate']:5.1f}%  "
            f"arm {row['arm']:3d}/{row['n']}={row['arm_rate']:5.1f}%  "
            f"delta {row['delta_pp']:+6.2f}pp  b/c {row['b_base_fail_arm_success']:3d}/{row['c_base_success_arm_fail']:3d}  "
            f"McNemar p={row['mcnemar_p']:.4g}  boot95 [{row['boot_ci_pp'][0]:+.2f},{row['boot_ci_pp'][1]:+.2f}]  "
            f"p_d={row['discordance']:.3f}  MDE80={'n/a' if row['mde80_pp'] is None else round(row['mde80_pp'], 2)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="/data2/cjtest_beat/long/logs")
    ap.add_argument("--arms", nargs="*", default=["vote", "reanchor"])
    ap.add_argument("--tasks", nargs="*", type=int, default=None)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    base, bdup = load(os.path.join(args.dir, "diag_base*__t*.jsonl"))
    print(f"BASE records {len(base)}  dups {len(bdup)}")
    if base:
        bt = sorted({k[0] for k in base})
        print(f"  tasks present {bt}; per-task counts "
              f"{ {t: sum(1 for k in base if k[0] == t) for t in bt} }")
        wall = np.array([r["wall_s"] for r in base.values()])
        steps = np.array([r["n_env_steps"] for r in base.values()])
        print(f"  wall/episode mean {wall.mean():.1f}s median {np.median(wall):.1f}s "
              f"min {wall.min():.1f} max {wall.max():.1f}")
        print(f"  env steps/episode mean {steps.mean():.0f} median {np.median(steps):.0f}")
        print(f"  GPU-hours (sum of per-episode wall) = {wall.sum()/3600:.2f}")

    out = {"base_records": len(base), "comparisons": {}}
    if base:
        kb, b, _ = vectorize(base, base, args.tasks)
        out["base_pooled"] = summarize(kb, b, b, "base vs base")
        print("\nBASE per-task:")
        bt = {}
        for t in sorted({k[0] for k in base}):
            kk = [k for k in base if k[0] == t]
            bb = np.array([base[k]["success"] for k in kk], dtype=bool)
            row = summarize(kk, bb, bb, f"base_t{t}")
            bt[t] = {"n": row["n"], "succ": row["base"], "rate": row["base_rate"],
                     "wilson": row["base_wilson"], "task": base[kk[0]]["task"]}
            print(f"  task{t} n={row['n']:3d} {row['base']:3d} = {row['base_rate']:5.1f}%  "
                  f"wilson [{row['base_wilson'][0]:.1f},{row['base_wilson'][1]:.1f}]  {base[kk[0]]['task'][:60]}")
        out["base_per_task"] = bt

    for arm in args.arms:
        recs, dup = load(os.path.join(args.dir, f"diag_{arm}*__t*.jsonl"))
        if not recs:
            print(f"\n== {arm}: no records")
            continue
        print(f"\n===== ARM {arm}: {len(recs)} records, dups {len(dup)}")
        keys, b, a = vectorize(base, recs, args.tasks)
        if not keys:
            print("  no paired keys")
            continue
        pooled = summarize(keys, b, a, arm)
        print("POOLED  " + fmt(pooled))
        per_task = {}
        for t in sorted({k[0] for k in keys}):
            kk = [k for k in keys if k[0] == t]
            bb = np.array([base[k]["success"] for k in kk], dtype=bool)
            aa = np.array([recs[k]["success"] for k in kk], dtype=bool)
            row = summarize(kk, bb, aa, f"task{t}")
            per_task[t] = row
            print(f"  task{t}  " + fmt(row))
        wt = np.array([r["wall_s"] for r in recs.values()])
        print(f"  wall/episode mean {wt.mean():.1f}s median {np.median(wt):.1f}s; "
              f"GPU-hours {wt.sum()/3600:.2f}; cost multiplier vs base "
              f"{(wt.mean()/np.mean([r['wall_s'] for r in base.values()])):.2f}x (wall-clock, not interleaved)")
        extra = {}
        if "n_escapes" in next(iter(recs.values())):
            esc = np.array([r.get("n_escapes", 0) for r in recs.values()])
            kk = [(r["task_id"], r["episode_idx"]) for r in recs.values()]
            succ = np.array([r["success"] for r in recs.values()])
            extra["escape_rate_any"] = float((esc > 0).mean())
            extra["escape_mean"] = float(esc.mean())
            if (esc > 0).any() and (esc == 0).any():
                extra["succ_with_escape"] = float(succ[esc > 0].mean())
                extra["succ_no_escape"] = float(succ[esc == 0].mean())
            print(f"  escapes: mean {esc.mean():.2f}/episode, any {100*(esc>0).mean():.1f}% of episodes; "
                  f"success when escape fired {extra.get('succ_with_escape')}, otherwise {extra.get('succ_no_escape')}")
        if "mean_margin" in next(iter(recs.values())):
            mm = np.array([r["mean_margin"] for r in recs.values() if r["mean_margin"] is not None])
            ss = np.array([r["success"] for r in recs.values() if r["mean_margin"] is not None])
            if len(np.unique(ss)) > 1:
                extra["auc_margin"] = float(auc(mm, ss))
                extra["r_margin"] = float(np.corrcoef(mm, ss)[0, 1])
                print(f"  confidence proxy: AUC(margin->success) {extra['auc_margin']:.3f}, "
                      f"point-biserial r {extra['r_margin']:.3f}")
        out["comparisons"][arm] = {"pooled": pooled, "per_task": per_task, "extra": extra,
                                   "n_records": len(recs), "dups": len(dup)}

    if args.out:
        with open(args.out, "w") as f:
            json.dump(out, f, indent=1)
        print(f"\nwrote {args.out}")


def auc(score, label):
    """Rank-based AUC of `score` for binary `label` (1 = positive)."""
    score = np.asarray(score, dtype=float)
    label = np.asarray(label, dtype=bool)
    n1, n0 = label.sum(), (~label).sum()
    if n1 == 0 or n0 == 0:
        return float("nan")
    order = np.argsort(score)
    ranks = np.empty(len(score), dtype=float)
    ranks[order] = np.arange(1, len(score) + 1)
    # average ties
    s_sorted = score[order]
    i = 0
    while i < len(s_sorted):
        j = i
        while j + 1 < len(s_sorted) and s_sorted[j + 1] == s_sorted[i]:
            j += 1
        if j > i:
            ranks[order[i:j + 1]] = np.mean(ranks[order[i:j + 1]])
        i = j + 1
    return float((ranks[label].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


if __name__ == "__main__":
    main()
