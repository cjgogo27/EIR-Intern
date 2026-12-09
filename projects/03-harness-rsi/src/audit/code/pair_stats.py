"""pair_stats.py - paired statistics and the noise-aware promotion decision for one candidate.

Pairs episodes by (task_id, episode_idx) with
  * the archived OpenVLA baseline (`base_archive.json`, 258/500) and
  * the current champion's per-episode records (the direct comparison the guardrail uses),
and reports exact McNemar, paired bootstrap CI, discordance, and the exact-McNemar 80 %-power
MDE at the pilot size actually used. The promotion rule is applied here, once, and written to
JSON so a later round cannot reinterpret it.

Guardrail (pre-registered in VALIDATION.md):
    PROMOTE  <=>  delta_pp > MDE80(n, p_d_from_first_50)   AND   paired 95 % CI lower bound > 0
The naive control rule is evaluated alongside it and recorded:
    PROMOTE_NAIVE  <=>  delta_pp > 0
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

RNG_SEED = 12345


def load_diag(pattern):
    recs, dup = {}, []
    for f in sorted(glob.glob(pattern)):
        for line in open(f):
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            k = (int(r["task_id"]), int(r["episode_idx"]))
            if k in recs:
                dup.append(k)
            recs[k] = r
    return recs, dup


def load_base(path, grid=None):
    d = json.load(open(path))["base_succ"]
    out = {}
    for k, v in d.items():
        t, e = (int(x) for x in k.split(","))
        if grid is None or (grid[0] <= e < grid[0] + grid[1]):
            out[(t, e)] = bool(v)
    return out


def mcnemar(b, a):
    disc_b = int(np.sum(~b & a))
    disc_c = int(np.sum(b & ~a))
    m = disc_b + disc_c
    p = 1.0 if m == 0 else float(binomtest(disc_b, m, 0.5).pvalue)
    return disc_b, disc_c, min(1.0, p)


def boot_delta(b, a, n_boot=10000, seed=RNG_SEED):
    rng = np.random.default_rng(seed)
    n = len(b)
    d = a.astype(float) - b.astype(float)
    idx = rng.integers(0, n, size=(n_boot, n))
    deltas = d[idx].mean(axis=1) * 100.0
    return float(np.percentile(deltas, 2.5)), float(np.percentile(deltas, 97.5))


def summarize(keys, b, a, label):
    n = len(b)
    nb, na = int(b.sum()), int(a.sum())
    db, dc, p = mcnemar(b, a)
    lo, hi = boot_delta(b, a)
    pd_ = (db + dc) / n if n else float("nan")
    return {
        "label": label, "n": n,
        "base": nb, "base_rate": 100.0 * nb / n, "base_wilson": [100 * x for x in wilson(nb, n)],
        "arm": na, "arm_rate": 100.0 * na / n, "arm_wilson": [100 * x for x in wilson(na, n)],
        "delta_pp": 100.0 * (na - nb) / n,
        "b_arm_only": db, "c_ref_only": dc, "mcnemar_p": p, "boot_ci_pp": [lo, hi],
        "discordance": pd_,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True)
    ap.add_argument("--arm_glob", required=True)
    ap.add_argument("--ref_glob", required=True)
    ap.add_argument("--base_json", default="/data2/cjtest_beat/oft/res/base_archive.json")
    ap.add_argument("--ep0", type=int, default=40)
    ap.add_argument("--neps", type=int, default=10)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pd_mode", default="first50", choices=("first50", "pooled"))
    ap.add_argument("--family", default="")
    ap.add_argument("--parent", default="champ25k")
    ap.add_argument("--desc", default="")
    ap.add_argument("--ckpt", default="")
    args = ap.parse_args()

    grid = (args.ep0, args.neps)
    recs, dup = load_diag(args.arm_glob)
    ref, rdup = load_diag(args.ref_glob)
    base = load_base(args.base_json, grid)
    if not recs:
        raise SystemExit(f"no candidate records matched {args.arm_glob}")

    # keys = the fixed pilot grid, restricted to the states this run covered
    keys = sorted([k for k in recs if grid[0] <= k[1] < grid[0] + grid[1]])
    keys = [k for k in keys if k in ref and f"{k[0]},{k[1]}" in
            {f"{t},{e}" for (t, e) in base}]
    if not keys:
        raise SystemExit("no paired keys")
    a = np.array([bool(recs[k]["success"]) for k in keys])
    r = np.array([bool(ref[k]["success"]) for k in keys])
    b = np.array([bool(base[k]) for k in keys])

    vs_ref = summarize(keys, r, a, f"{args.id}_vs_champion")
    vs_base = summarize(keys, b, a, f"{args.id}_vs_baseline")

    # ---- the pre-computed threshold: discordance from the first ~50 episodes of this pilot ----
    first = keys[:50] if len(keys) >= 50 else keys
    idx = [keys.index(k) for k in first]
    pd50 = (int(np.sum(r[idx] != a[idx]))) / len(first)
    n_used = len(keys)
    pd_used = pd50 if args.pd_mode == "first50" else vs_ref["discordance"]
    pd_note = "first-50 discordance" if args.pd_mode == "first50" else "pooled discordance"
    if not (0.0 < pd_used < 1.0):
        # a zero-discordance prefix cannot bound an MDE; fall back to the pooled discordance, and
        # only then to the 1/n continuity correction. The fallback is recorded, never silent.
        alt = vs_ref["discordance"]
        if 0.0 < alt < 1.0:
            pd_used, pd_note = alt, (f"first-50 discordance was {pd50:.3f}; fell back to pooled "
                                     f"discordance {alt:.3f}")
        else:
            pd_used = max(1.0 / n_used, 1e-3)
            pd_note = f"zero discordance everywhere; 1/n continuity correction {pd_used:.4f}"
    pd_for_mde = pd_used
    mde_pp = mde(n_used, pd_for_mde)
    mde_pp_full = mde(n_used, vs_ref["discordance"]) if 0.0 < vs_ref["discordance"] < 1.0 else None

    ci_lo, ci_hi = vs_ref["boot_ci_pp"]
    gate_delta = bool(mde_pp is not None and vs_ref["delta_pp"] > mde_pp)
    gate_ci = bool(ci_lo > 0.0)
    promote = bool(gate_delta and gate_ci)
    reasons = []
    if mde_pp is None:
        reasons.append(
            f"MDE80 unattainable at n={n_used} with p_d={pd_for_mde:.4f}: the largest paired "
            f"effect the design can express is p_d itself ({100 * pd_for_mde:.1f} pp), below what "
            f"80 % power requires at this n, so no candidate can be promoted under this rule")
    elif not gate_delta:
        reasons.append(f"delta {vs_ref['delta_pp']:+.2f} pp <= MDE80 {mde_pp:.2f} pp")
    if not gate_ci:
        if ci_hi < 0.0:
            reasons.append(f"paired 95% CI [{ci_lo:+.2f}, {ci_hi:+.2f}] is entirely BELOW 0: the "
                           f"candidate is significantly worse than the champion")
        else:
            reasons.append(f"paired 95% CI [{ci_lo:+.2f}, {ci_hi:+.2f}] includes 0")
    out = {
        "id": args.id, "family": args.family, "parent": args.parent, "desc": args.desc,
        "ckpt": args.ckpt, "grid": {"ep0": args.ep0, "neps": args.neps, "n_keys": n_used},
        "n_records": len(recs), "n_dups": len(dup), "ref_records": len(ref), "ref_dups": len(rdup),
        "vs_champion": vs_ref, "vs_baseline": vs_base,
        "first_n": len(first), "p_d_first": pd50, "pd_mode": args.pd_mode,
        "pd_used_for_mde": pd_used, "pd_note": pd_note, "mde80_pp": mde_pp,
        "mde80_pp_pooled_pd": mde_pp_full,
        "gate_delta_gt_mde": gate_delta, "gate_ci_excludes_zero": gate_ci,
        "PROMOTE": promote, "PROMOTE_NAIVE": bool(vs_ref["delta_pp"] > 0.0),
        "reasons": reasons if reasons else ["cleared both gates"],
        "wall_s_total": float(sum(recs[k].get("wall_s", 0.0) for k in keys)),
    }
    # per task
    per_task = {}
    for t in sorted({k[0] for k in keys}):
        kk = [k for k in keys if k[0] == t]
        bb = np.array([bool(ref[k]["success"]) for k in kk])
        aa = np.array([bool(recs[k]["success"]) for k in kk])
        db, dc, p = mcnemar(bb, aa)
        per_task[t] = {"n": len(kk), "champ": int(bb.sum()), "cand": int(aa.sum()),
                       "delta_pp": 100.0 * (int(aa.sum()) - int(bb.sum())) / len(kk),
                       "mcnemar_p": p}
    out["per_task"] = per_task
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(out, open(args.out, "w"), indent=1)

    print(f"== {args.id} ({args.family}) vs champion, n={n_used}")
    mde_s = "n/a" if mde_pp is None else f"{mde_pp:.2f}"
    print(f"   champion {vs_ref['base']} ({vs_ref['base_rate']:.1f}%)  candidate {vs_ref['arm']} "
          f"({vs_ref['arm_rate']:.1f}%)  delta {vs_ref['delta_pp']:+.2f} pp  "
          f"b/c {vs_ref['b_arm_only']}/{vs_ref['c_ref_only']}  p={vs_ref['mcnemar_p']:.4g}  "
          f"CI [{ci_lo:+.2f}, {ci_hi:+.2f}]  p_d(50)={pd50:.3f}  MDE80={mde_s} pp  [{pd_note}]")
    print(f"   vs baseline: {vs_base['base']} -> {vs_base['arm']}  "
          f"delta {vs_base['delta_pp']:+.2f} pp  p={vs_base['mcnemar_p']:.4g}")
    print(f"   GUARDRAIL {'PROMOTE' if promote else 'REJECT'}: {'; '.join(out['reasons'])}")
    print(f"   naive rule would {'promote' if out['PROMOTE_NAIVE'] else 'reject'}")
    print(f"   wrote {args.out}")


if __name__ == "__main__":
    main()
