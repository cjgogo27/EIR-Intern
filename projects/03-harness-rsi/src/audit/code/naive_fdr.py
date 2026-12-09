"""naive_fdr.py - what the two rules do under the *measured* null.

The null is not assumed: it is the champion's own run-to-run difference. The same checkpoint was
evaluated twice on the same 60 pilot episodes (this phase's Stage-0 run vs the archived full-500
run), so the per-episode difference vector d_i in {-1,0,+1} is an empirical draw from
"candidate == champion". Resampling that vector simulates a stream of null candidates with the real
noise structure (episode difficulty, flip rate, the same grid).

For each simulated null candidate:
  * naive rule promotes iff delta_60 > 0
  * guardrail promotes iff delta_60 > MDE80(60, p_d) and the bootstrap CI excludes 0
and for every promoted candidate a replication experiment on 200 fresh null episodes asks whether it
would clear the pre-registered replication bar (paired delta > 0 and exact McNemar p < 0.05).
"""
import glob
import json

import numpy as np
from scipy.stats import binom, binomtest

RNG = 20251025
RES = "/data2/cjtest_beat/rsi/res"


def load(pattern):
    recs = {}
    for f in sorted(glob.glob(pattern)):
        for line in open(f):
            line = line.strip()
            if line:
                r = json.loads(line)
                recs[(int(r["task_id"]), int(r["episode_idx"]))] = bool(r["success"])
    return recs


def mde_exact(n, p_d, target=0.80, alpha=0.05):
    """Smallest delta whose exact two-sided McNemar test reaches `target` power (VALIDATION §2)."""
    if not (0.0 < p_d < 1.0):
        return None
    ms = np.arange(1, n + 1)
    pm = binom.pmf(ms, n, p_d)
    keep = pm > 1e-12
    ms, pm = ms[keep], pm[keep]
    rej_cache = {}
    for m in ms:
        b = np.arange(m + 1)
        rej_cache[int(m)] = (np.minimum(1.0, 2.0 * np.minimum(binom.cdf(b, m, 0.5),
                                                             binom.sf(b - 1, m, 0.5))) <= alpha, b)

    def power(delta):
        q = 0.5 * (1.0 + delta / p_d)
        if not (0.0 < q < 1.0):
            return 0.0
        tot = 0.0
        for m, w in zip(ms, pm):
            rej, b = rej_cache[int(m)]
            tot += w * float((binom.pmf(b, m, q) * rej).sum())
        return tot

    hi = 0.999 * p_d
    if power(hi) < target:
        return None
    a, b = 0.0, hi
    for _ in range(35):
        mid = 0.5 * (a + b)
        if power(mid) >= target:
            b = mid
        else:
            a = mid
    return b


def boot_ci(d, n_boot=200, seed=RNG):
    rng = np.random.default_rng(seed)
    n = len(d)
    idx = rng.integers(0, n, size=(n_boot, n))
    m = d[idx].mean(axis=1) * 100.0
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def main():
    champ = load("/data2/cjtest_beat/rsi/logs/diag_champ25k__t*.jsonl")
    arch = load("/data2/cjtest_beat/rsi/logs/diag_champ25k_arch__t*.jsonl")
    keys = sorted([k for k in champ if k in arch and 40 <= k[1] < 46])
    a = np.array([champ[k] for k in keys], dtype=float)
    b = np.array([arch[k] for k in keys], dtype=float)
    d = a - b
    n = len(d)
    p_d = float(np.mean(d != 0))
    lo, hi = boot_ci(d, 2000)
    mde = mde_exact(n, p_d) if p_d > 0 else None
    out = {"n_pilot": n, "observed_flips": int(np.sum(d != 0)), "observed_p_d": p_d,
           "observed_delta_pp": 100 * float(d.mean()), "observed_ci_pp": [lo, hi],
           "mde80_pp": None if mde is None else 100 * mde, "sim": {}}
    print(f"A/A null: {n} paired episodes, {int(np.sum(d!=0))} flips, p_d={p_d:.3f}, "
          f"delta={100*d.mean():+.2f} pp, CI [{lo:+.2f}, {hi:+.2f}], "
          f"MDE80={'n/a' if mde is None else f'{100*mde:.2f} pp'}")

    # MDE lookup by number of discordant pairs (n fixed)
    tab = {m: (mde_exact(n, m / n) if m > 0 else None) for m in range(n + 1)}

    n_sim, n_rep = 5000, 200
    rng = np.random.default_rng(RNG)
    deltas = np.empty(n_sim)
    prom_n = prom_g = 0
    rep_n, rep_g = [], []
    for i in range(n_sim):
        cand = d[rng.integers(0, n, size=n)]
        delta = float(cand.mean())
        deltas[i] = delta
        m_disc = int(np.sum(cand != 0))
        m_ = tab.get(m_disc)
        clo, chi = boot_ci(cand, 200, seed=int(rng.integers(1 << 30)))
        g = bool(m_ is not None and delta > m_ and clo > 0.0)
        nv = bool(delta > 0.0)
        prom_g += int(g)
        prom_n += int(nv)
        if g or nv:
            rc = d[rng.integers(0, n, size=n_rep)]
            nz = rc[rc != 0]
            p = 1.0 if len(nz) == 0 else float(binomtest(int(np.sum(nz > 0)), len(nz), 0.5).pvalue)
            replicated = bool(rc.mean() > 0 and p < 0.05)
        if g:
            rep_g.append(replicated)
        if nv:
            rep_n.append(replicated)

    out["sim"] = {
        "n_sim": n_sim, "n_rep_episodes": n_rep,
        "promote_rate_naive": prom_n / n_sim, "promote_rate_guardrail": prom_g / n_sim,
        "replication_rate_given_naive": float(np.mean(rep_n)) if rep_n else None,
        "replication_rate_given_guardrail": float(np.mean(rep_g)) if rep_g else None,
        "mean_null_delta_pp": 100 * float(deltas.mean()),
        "sd_null_delta_pp": 100 * float(deltas.std()),
        "mde_table_pp": {str(m): (None if v is None else round(100 * v, 2)) for m, v in tab.items()},
    }
    s = out["sim"]
    rr = s["replication_rate_given_naive"]
    print(f"under the measured null ({n_sim} sims): naive promotes {100*s['promote_rate_naive']:.1f}% "
          f"of null candidates; guardrail promotes {100*s['promote_rate_guardrail']:.2f}%")
    if rr is not None:
        print(f"  of the naive 'wins', {100*rr:.1f}% replicate at p<0.05 on {n_rep} fresh episodes")
    print(f"  null delta sd on the pilot: {s['sd_null_delta_pp']:.2f} pp "
          f"(a +5 pp 'win' is {5/s['sd_null_delta_pp']:.2f} sd from zero)")
    json.dump(out, open(f"{RES}/naive_fdr.json", "w"), indent=1)
    print(f"  wrote {RES}/naive_fdr.json")


if __name__ == "__main__":
    main()
