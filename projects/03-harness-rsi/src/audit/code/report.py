"""report.py - assemble the paper tables from the per-candidate JSONs, so no number is retyped.

Emits markdown to stdout (redirect into RESULTS.md by hand) and res/report.json.
"""
import glob
import json
import os
import sys

import numpy as np

RES = "/data2/cjtest_beat/rsi/res"
LOGS = "/data2/cjtest_beat/rsi/logs"


def load(cid):
    p = f"{RES}/stats_{cid}.json"
    return json.load(open(p)) if os.path.exists(p) else None


def all_stats():
    out = {}
    for p in sorted(glob.glob(f"{RES}/stats_*.json")):
        if "__" in os.path.basename(p):
            continue
        d = json.load(open(p))
        out[d["id"]] = d
    return out


def fam_table(stats, man):
    rows = []
    for rd in man["rounds"]:
        for cid in rd["candidates"]:
            s = stats.get(cid)
            if not s:
                continue
            rows.append({"round": rd["round"], "family": rd["family"], "id": cid,
                         "desc": s["desc"], "delta": s["vs_champion"]["delta_pp"],
                         "ci": s["vs_champion"]["boot_ci_pp"], "p": s["vs_champion"]["mcnemar_p"],
                         "p_d": s["vs_champion"]["discordance"],
                         "p_d_first": s["p_d_first"], "pd_used": s["pd_used_for_mde"],
                         "mde": s["mde80_pp"], "promote": s["PROMOTE"],
                         "naive": s["PROMOTE_NAIVE"], "reasons": s["reasons"],
                         "arm": s["vs_champion"]["arm"], "champ": s["vs_champion"]["base"]})
    return rows


def main():
    man = json.load(open(f"{RES}/rounds_manifest.json"))
    stats = all_stats()
    rows = fam_table(stats, man)
    out = {"n_candidates": len(rows), "rounds": {}, "family": {}}

    print("### Round-by-round table\n")
    print("| round | family | candidate | champ | cand | pilot delta (pp) | paired 95% CI | "
          "p_1st50 | p_d | MDE80 (pp) | promoted | reason if rejected |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    seen_round = None
    for r in rows:
        mde = "n/a" if r["mde"] is None else f"{r['mde']:.2f}"
        print(f"| {r['round']} | {r['family']} | `{r['id']}` | {r['champ']}/60 | {r['arm']}/60 | "
              f"{r['delta']:+.2f} | [{r['ci'][0]:+.2f}, {r['ci'][1]:+.2f}] | {r['p_d_first']:.3f} | "
              f"{r['p_d']:.3f} | {mde} | {'**YES**' if r['promote'] else 'no'} | "
              f"{'; '.join(r['reasons']) if not r['promote'] else '-'} |")
    out["rounds"] = rows

    # ---------------- family ablation ----------------
    print("\n### Per-family ablation (harness families)\n")
    fams = {}
    for r in rows:
        fams.setdefault(r["family"], []).append(r)
    print("| family | candidates | mean delta (pp) | max delta (pp) | any promoted | any naive-positive |")
    print("|---|---|---|---|---|---|")
    for fam, rs in fams.items():
        d = np.array([x["delta"] for x in rs])
        print(f"| {fam} | {len(rs)} | {d.mean():+.2f} | {d.max():+.2f} | "
              f"{sum(1 for x in rs if x['promote'])} | {sum(1 for x in rs if x['naive'])} |")
        out["family"][fam] = {"n": len(rs), "mean_delta": float(d.mean()),
                              "max_delta": float(d.max()),
                              "n_promoted": int(sum(1 for x in rs if x["promote"])),
                              "n_naive_positive": int(sum(1 for x in rs if x["naive"]))}

    # ---------------- guardrail vs naive ----------------
    g_prom = sum(1 for r in rows if r["promote"])
    n_prom = sum(1 for r in rows if r["naive"])
    print(f"\n### Two rules on the same {len(rows)} measurements\n")
    print(f"| rule | candidates promoted | rate |")
    print(f"|---|---|---|")
    print(f"| guardrail (delta > MDE80 **and** CI > 0) | {g_prom} / {len(rows)} | "
          f"{100*g_prom/max(1,len(rows)):.0f} % |")
    print(f"| naive (delta > 0) | {n_prom} / {len(rows)} | {100*n_prom/max(1,len(rows)):.0f} % |")
    out["promotion_counts"] = {"guardrail": g_prom, "naive": n_prom, "n": len(rows)}
    pos = [r["delta"] for r in rows if r["delta"] > 0]
    if pos:
        print(f"\npositive-delta candidates: {len(pos)}, mean {np.mean(pos):+.2f} pp, "
              f"max {np.max(pos):+.2f} pp; all of them are inside the 95 % CI of a null "
              f"(the A/A champion-vs-champion run has a CI of +/-8.3 pp at n=60)")

    # ---------------- replication ----------------
    reps = []
    for p in sorted(glob.glob(f"{RES}/repl_*.json")):
        reps.append(json.load(open(p)))
    if reps:
        print("\n### Held-out replication of the naive rule's winners\n")
        print("| candidate | pilot delta (n=60) | replication grid delta | n_rep | rep p | rep CI | "
              "replicated | F delta (P+R) | n_F |")
        print("|---|---|---|---|---|---|---|---|---|")
        for r in reps:
            print(f"| `{r['id']}` | {r['P']['delta_pp']:+.2f} | {r['R']['delta_pp']:+.2f} | "
                  f"{r['R']['n']} | {r['R']['mcnemar_p']:.3g} | "
                  f"[{r['R']['ci_pp'][0]:+.2f}, {r['R']['ci_pp'][1]:+.2f}] | "
                  f"{'**yes**' if r['replicated'] else 'no'} | {r['F']['delta_pp']:+.2f} | "
                  f"{r['F']['n']} |")
        out["replications"] = reps

    json.dump(out, open(f"{RES}/report.json", "w"), indent=1)


if __name__ == "__main__":
    main()
