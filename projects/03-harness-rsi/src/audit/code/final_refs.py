"""final_refs.py - the champion's 500-episode score against the four references, with the right test
for each kind of reference.

  reproduced baseline 51.60 %  -> PAIRED (episode-for-episode), exact McNemar + paired bootstrap CI
  OpenVLA paper 53.7 +/- 1.3   -> UNPAIRED (a paper number cannot be paired); exact one-sample
                                  binomial test of the arm's 500 episodes against p=0.537, plus the
                                  position of the arm's Wilson CI relative to the 53.7 +/- 1.3 band
  OFT @ step 25,000 (76.4 %)   -> identity reference: the champion IS that checkpoint, delta 0 by
                                  construction; for any promoted candidate it is a paired comparison
                                  against the archived per-episode records
  OFT paper (four-suite mean)  -> UNPAIRED; the pinned OFT reference states 97.1 % (task-specific
                                  checkpoints) / 96.8 % (one combined policy) averaged over the four
                                  suites and does not publish a per-suite Long number, so the
                                  comparison is against 97.1 % and is labelled as an average.
"""
import argparse
import glob
import json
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm_glob", default="/data2/cjtest_beat/rsi/logs/diag_champ25k_arch__t*.jsonl")
    ap.add_argument("--base_json", default="/data2/cjtest_beat/oft/res/base_archive.json")
    ap.add_argument("--label", default="champ25k")
    ap.add_argument("--out", default="/data2/cjtest_beat/rsi/res/final_refs.json")
    ap.add_argument("--band_lo", type=float, default=52.4)
    ap.add_argument("--band_hi", type=float, default=55.0)
    args = ap.parse_args()

    arm = load(args.arm_glob)
    base = {tuple(int(x) for x in k.split(",")): bool(v)
            for k, v in json.load(open(args.base_json))["base_succ"].items()}
    keys = sorted(set(arm) & set(base))
    a = np.array([bool(arm[k]["success"]) for k in keys])
    b = np.array([bool(base[k]) for k in keys])
    n, na, nb = len(keys), int(a.sum()), int(b.sum())
    bo = int(np.sum(~b & a))
    co = int(np.sum(b & ~a))
    m = bo + co
    p_paired = float(min(1.0, binomtest(bo, m, 0.5).pvalue)) if m else 1.0
    rng = np.random.default_rng(RNG)
    d = a.astype(float) - b.astype(float)
    idx = rng.integers(0, n, size=(10000, n))
    boot = d[idx].mean(axis=1) * 100.0
    ci = [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))]
    pd_ = m / n

    out = {"label": args.label, "n": n, "arm": na, "arm_rate": 100.0 * na / n,
           "arm_wilson": [100 * x for x in wilson(na, n)],
           "base": nb, "base_rate": 100.0 * nb / n, "b": bo, "c": co,
           "discordance": pd_, "mde80_pp": (mde(n, pd_) if 0.0 < pd_ < 1.0 else None),
           "vs_reproduced_51_6": {
               "kind": "paired", "delta_pp": 100.0 * (na - nb) / n,
               "mcnemar_exact_p": p_paired, "paired_ci_pp": ci},
           "vs_oft_at_25k_76_4": {
               "kind": "identity",
               "note": "the champion is ckpt/step_25000.pt; delta 0 by construction",
               "delta_pp": 0.0},
           "refs_unpaired": {}}
    for lab, p0 in (("openvla_paper_53_7", 0.537), ("oft_paper_97_1", 0.971),
                    ("oft_paper_combined_96_8", 0.968)):
        lo, hi = wilson(na, n)
        out["refs_unpaired"][lab] = {
            "kind": "unpaired", "reference_rate": 100 * p0,
            "delta_pp": 100.0 * (na / n - p0),
            "exact_binomial_p_vs_reference": float(min(1.0, binomtest(na, n, p0).pvalue)),
            "arm_wilson_excludes_reference": bool(100 * lo > 100 * p0 or 100 * hi < 100 * p0)}
    # the paper's own +/- 1.3 band around 53.7
    lo, hi = out["arm_wilson"]
    out["refs_unpaired"]["openvla_paper_53_7"]["position_vs_band"] = {
        "band_pp": [args.band_lo, args.band_hi],
        "arm_wilson_pp": [lo, hi],
        "arm_ci_entirely_above_band": bool(lo > args.band_hi)}
    # per task
    per = {}
    for t in range(10):
        kk = [k for k in keys if k[0] == t]
        aa = np.array([bool(arm[k]["success"]) for k in kk])
        bb = np.array([bool(base[k]) for k in kk])
        b1 = int(np.sum(~bb & aa))
        c1 = int(np.sum(bb & ~aa))
        per[t] = {"n": len(kk), "arm": int(aa.sum()), "base": int(bb.sum()),
                  "delta_pp": 100.0 * (int(aa.sum()) - int(bb.sum())) / len(kk),
                  "b": b1, "c": c1,
                  "mcnemar_p": float(min(1.0, binomtest(b1, b1 + c1, 0.5).pvalue)) if (b1 + c1) else 1.0}
    out["per_task"] = per
    json.dump(out, open(args.out, "w"), indent=1)

    print(f"{args.label}: {na}/{n} = {100*na/n:.2f}%  Wilson [{lo:.2f}, {hi:.2f}]")
    print(f"  vs reproduced baseline {nb}/{n} = {100*nb/n:.2f}%: paired delta "
          f"{out['vs_reproduced_51_6']['delta_pp']:+.2f} pp  b/c {bo}/{co}  p={p_paired:.3g}  "
          f"CI [{ci[0]:+.2f}, {ci[1]:+.2f}]  p_d={pd_:.3f}")
    for lab, r in out["refs_unpaired"].items():
        print(f"  vs {lab} ({r['reference_rate']:.1f}%): delta {r['delta_pp']:+.2f} pp  "
              f"unpaired exact p={r['exact_binomial_p_vs_reference']:.3g}  "
              f"Wilson excludes ref={r['arm_wilson_excludes_reference']}")
    print(f"  wrote {args.out}")


if __name__ == "__main__":
    main()
