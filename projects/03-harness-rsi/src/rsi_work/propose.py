"""propose.py - the policy's own failure analysis, emitted as a practice-distribution artifact.

This is the RSI coupling: round r+1 collects data under the distribution that pi_r proposes from its
OWN measured failures (guard panel states 40-44 + reporting panel states 45-49). The analyzer is
fixed; the artifact is a function of the current policy's episode outcomes, so what changes across
rounds is what the improver knows about itself.
"""
import argparse
import glob
import json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--diag", required=True, help="glob of diag jsonl for the current policy")
    ap.add_argument("--round", type=int, required=True)
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--n_next", type=int, default=400)
    ap.add_argument("--sigma_scale", type=float, default=1.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    recs = []
    for g in args.diag.split(","):
        for p in glob.glob(g):
            recs += [json.loads(l) for l in open(p) if l.strip()]
    assert recs, "no diag records"
    task = {t: [0, 0] for t in range(10)}
    state = {}
    for r in recs:
        t = int(r["task"]); s = int(r.get("state", r.get("episode_idx", 0)))
        task[t][1] += 1; task[t][0] += int(r["success"])
        st = state.setdefault(s, [0, 0]); st[1] += 1; st[0] += int(r["success"])
    fr = {t: 1.0 - task[t][0] / max(1, task[t][1]) for t in range(10)}
    # smoothed failure weights, floor 0.05 so no task is dropped entirely
    w = {t: max(0.05, (fr[t] * task[t][1] + 1.0) / (task[t][1] + 2.0)) for t in range(10)}
    tot = sum(w.values())
    weights = {str(t): w[t] / tot for t in range(10)}
    pool = sorted([s for s in state if state[s][1] > 0])
    rationale = (
        "Round %d policy failed %d/%d episodes. Per-task failures: %s. "
        "Per-state failures: %s. Proposed next round: task weights proportional to smoothed "
        "per-task failure rates (weights %s), states %s, corrective sigma x%.2f, %d episodes."
        % (args.round, sum(v[1] - v[0] for v in task.values()), sum(v[1] for v in task.values()),
           ", ".join("t%d %d/%d" % (t, task[t][1] - task[t][0], task[t][1]) for t in range(10)),
           ", ".join("s%d %d/%d" % (s, state[s][1] - state[s][0], state[s][1]) for s in pool),
           ", ".join("%s=%.3f" % (k, v) for k, v in weights.items()), pool, args.sigma_scale,
           args.n_next))
    out = {"round": args.round, "policy_ckpt": args.ckpt, "n_episodes_next": args.n_next,
           "task_weights": weights, "state_pool": pool, "sigma_scale": args.sigma_scale,
           "failure_counts": {"per_task": {str(t): {"n": task[t][1], "succ": task[t][0],
                                                    "fail": task[t][1] - task[t][0]} for t in range(10)},
                              "per_state": {str(s): {"n": state[s][1], "succ": state[s][0]} for s in pool}},
           "rationale": rationale, "source": args.diag}
    json.dump(out, open(args.out, "w"), indent=1)
    print(json.dumps({"event": "proposal", "out": args.out, "weights": weights,
                      "pool": pool, "n": args.n_next, "fail_total": out["failure_counts"]}, indent=1))


if __name__ == "__main__":
    main()