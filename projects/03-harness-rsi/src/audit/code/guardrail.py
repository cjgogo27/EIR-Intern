"""guardrail.py - replay the two promotion rules over the round records and build the tables.

Both rules see the identical measurements (each candidate's paired delta against the champion on
the fixed pilot grid). They differ only in the decision:

  guardrail : PROMOTE iff delta_pp > MDE80(n, p_d(first 50)) AND paired 95% CI lower bound > 0
  naive     : PROMOTE iff delta_pp > 0

The guardrail loop's parent is the current champion; the naive loop's parent changes every time it
promotes. Because every candidate was measured against the same reference (the seed champion), the
naive replay uses exactly the numbers a naive practitioner would have had on round 1 -- and on
later rounds it promotes whatever is largest among the candidates measured in that round, which is
what "promote any positive delta, one candidate per round" means when the parent changes but the
measurement reference does not.
"""
import argparse
import json
import os

RES = "/data2/cjtest_beat/rsi/res"


def load_stats(cid):
    p = f"{RES}/stats_{cid}.json"
    if not os.path.exists(p):
        return None
    return json.load(open(p))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=f"{RES}/rounds_manifest.json")
    ap.add_argument("--out", default=f"{RES}/loop.json")
    args = ap.parse_args()
    man = json.load(open(args.manifest))
    rounds = man["rounds"]

    g_champ, n_champ = man["seed"], man["seed"]
    g_log, n_log = [], []
    for rd in rounds:
        cands = [c for c in rd["candidates"] if load_stats(c)]
        # ---------------- guardrail ----------------
        g_rows = []
        promoted = None
        for cid in cands:
            st = load_stats(cid)
            d = st["vs_champion"]["delta_pp"]
            g_rows.append({"id": cid, "family": st["family"], "delta_pp": d,
                           "ci": st["vs_champion"]["boot_ci_pp"],
                           "p": st["vs_champion"]["mcnemar_p"],
                           "p_d": st["vs_champion"]["discordance"],
                           "p_d_first": st.get("p_d_first"),
                           "mde": st["mde80_pp"], "PROMOTE": st["PROMOTE"],
                           "reasons": st["reasons"], "PROMOTE_NAIVE": st["PROMOTE_NAIVE"]})
            if st["PROMOTE"]:
                if promoted is None or d > promoted[1]:
                    promoted = (cid, d)
        if promoted:
            g_champ = promoted[0]
        g_log.append({"round": rd["round"], "family": rd["family"], "parent": g_champ
                      if promoted is None else rd.get("parent", g_champ),
                      "candidates": g_rows, "promoted": promoted[0] if promoted else None})

        # ---------------- naive ----------------
        n_rows = []
        nprom = None
        for cid in cands:
            st = load_stats(cid)
            d = st["vs_champion"]["delta_pp"]
            n_rows.append({"id": cid, "delta_pp": d, "PROMOTE_NAIVE": st["PROMOTE_NAIVE"]})
            if st["PROMOTE_NAIVE"]:
                if nprom is None or d > nprom[1]:
                    nprom = (cid, d)
        if nprom:
            n_champ = nprom[0]
        n_log.append({"round": rd["round"], "candidates": n_rows,
                      "promoted": nprom[0] if nprom else None})

    out = {"seed": man["seed"], "guardrail": {"final_champion": g_champ, "rounds": g_log},
           "naive": {"final_champion": n_champ, "rounds": n_log}}
    json.dump(out, open(args.out, "w"), indent=1)

    # ------------------------------------------------------------------ markdown
    print("\n### Guardrail loop\n")
    print("| round | family | candidate | pilot delta vs champion (pp) | paired 95% CI | "
          "p_d(first 50) | MDE80 threshold (pp) | promoted | reason if rejected |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in g_log:
        for row in r["candidates"]:
            ms = "unattainable" if row["mde"] is None else f"{row['mde']:.2f}"
            print(f"| {r['round']} | {row['family']} | `{row['id']}` | {row['delta_pp']:+.2f} | "
                  f"[{row['ci'][0]:+.2f}, {row['ci'][1]:+.2f}] | {row['p_d_first']:.3f} | "
                  f"{ms} | {'**YES**' if row['PROMOTE'] else 'no'} | "
                  f"{'; '.join(row['reasons']) if not row['PROMOTE'] else '-'} |")
    print(f"\nguardrail final champion: **{g_champ}**\n")
    print("### Naive rule (promote any positive delta)\n")
    print("| round | candidates (delta pp) | promoted by naive rule |")
    print("|---|---|---|")
    for r in n_log:
        cells = ", ".join(f"`{c['id']}` {c['delta_pp']:+.2f}" for c in r["candidates"])
        print(f"| {r['round']} | {cells} | `{r['promoted']}` |")
    print(f"\nnaive final champion: **{n_champ}**")
    n_prom = sum(1 for r in n_log if r["promoted"])
    n_g = sum(1 for r in g_log if r["promoted"])
    print(f"\nrounds where each rule promoted: guardrail {n_g}/{len(g_log)}, naive {n_prom}/{len(n_log)}")


if __name__ == "__main__":
    main()
