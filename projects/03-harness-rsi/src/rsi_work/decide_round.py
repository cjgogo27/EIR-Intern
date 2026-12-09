"""decide_round.py - guard decision + reporting-panel delta + gain per 100 new corrections."""
import argparse
import glob
import json
import sys

sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")
from stats_rsi import compare, load

R = "/data2/cjtest_method/rsi_loop"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inc", required=True, help="tag of incumbent panels")
    ap.add_argument("--cand", required=True, help="tag of candidate panels")
    ap.add_argument("--round", type=int, required=True)
    ap.add_argument("--n_corr", type=int, default=0)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    inc_g = load([f"{R}/res/panels_{args.inc}/guard.jsonl"])
    inc_r = load([f"{R}/res/panels_{args.inc}/report.jsonl"])
    ca_g = load([f"{R}/res/panels_{args.cand}/guard.jsonl"])
    ca_r = load([f"{R}/res/panels_{args.cand}/report.jsonl"])
    g = compare(inc_g, ca_g)
    r = compare(inc_r, ca_r)
    accept = bool(g.get("delta_pp", -1) > 0 and g.get("p_mcnemar", 1) < 0.10)
    out = {"round": args.round, "incumbent": args.inc, "candidate": args.cand,
           "guard": g, "report": r, "ACCEPT": accept, "n_corrections": args.n_corr,
           "gain_per_100_corrections_pp": (100.0 * r["delta_pp"] / args.n_corr) if args.n_corr else None}
    print(json.dumps(out, indent=1, default=float))
    if args.out:
        json.dump(out, open(args.out, "w"), indent=1, default=float)


if __name__ == "__main__":
    main()