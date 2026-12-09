#!/usr/bin/env python3
"""Route E -- recovery ON/OFF measurement through the SHARED harness.

The metric code and every threshold stay in `/home/eir/cjfrank/piper_rsi/measure.py`.
This driver only decides WHICH pose primitive the arm exposes:

  off_plain     : untouched `arm.move`                     (== the frozen baseline)
  off_verified  : `arm.move` -> Verifier(recovery=False)    (must be IDENTICAL)
  on_verified   : `arm.move` -> Verifier(recovery=True)     (the experimental arm)

Making `off_plain == off_verified` row-for-row is the evidence that the verifier is
behaviour-neutral when its recovery switch is off, and that any difference in the
`on` arm comes from recovery alone -- not from the measurement path.

Usage:
  MUJOCO_GL=egl .venv-eval/bin/python -B out/run_metrics.py --seed 0 \
      --out out/metrics.json --logdir out/metrics_logs
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np

HARNESS_DIR = "/home/eir/cjfrank/piper_rsi"
AGENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (HARNESS_DIR, os.path.join(AGENT_DIR, "out"), AGENT_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import measure                      # the ONE shared harness
from verifier import Verifier, RECOVERY_MAX_RETRIES_PER_CALL, \
    RECOVERY_MAX_RETRIES_PER_EPISODE


def _pairstats(rows_off, rows_on):
    off = {r["target"]: r for r in rows_off}
    on = {r["target"]: r for r in rows_on}
    fixed = [t for t in off if (not off[t]["landed"]) and on[t]["landed"]]
    broke = [t for t in off if off[t]["landed"] and (not on[t]["landed"])]
    same = [t for t in off if off[t]["landed"] == on[t]["landed"]]
    deltas = {}
    for t in off:
        a = off[t].get("cmd_err_mm")
        b = on[t].get("cmd_err_mm")
        if a is not None and b is not None:
            deltas[t] = round(float(b) - float(a), 3)
    improved = sum(1 for v in deltas.values() if v < -1e-9)
    worsened = sum(1 for v in deltas.values() if v > 1e-9)
    return {"n_targets": len(off), "not_landed_to_landed": sorted(fixed),
            "landed_to_not_landed": sorted(broke),
            "unchanged_landed_status": sorted(same),
            "err_delta_mm": deltas,
            "targets_with_smaller_error": improved,
            "targets_with_larger_error": worsened,
            "targets_with_equal_error": len(deltas) - improved - worsened}


def run_arm(seed, n, tol_mm, tol_deg, hold_s, mode, log_path=None):
    """One full dynamic pass with the harness' own `run_dynamic`."""
    cfg, env, ik, arm, HOME, ROBOT = measure.build(seed)
    t0 = time.time()
    ver = None
    if mode in ("off_verified", "on_verified"):
        real = arm.move
        ver = Verifier(env, arm, log_path=log_path,
                       recovery=(mode == "on_verified"), move_call=real)

        def wrapped(target_pos, target_quat=None, _real=real, _ver=ver):
            r = _ver.move(list(target_pos),
                          None if target_quat is None else target_quat)
            return r.achieved["arm_status"]

        arm.move = wrapped          # instance attribute shadows the bound method
    rows = None
    rows, summary = measure.run_dynamic(cfg, env, ik, arm, HOME, n, seed,
                                        tol_mm, tol_deg, hold_s)
    out = {"mode": mode, "summary": summary, "rows": rows,
           "scene": measure.scene_state(env), "robot": ROBOT,
           "sim_steps": int(getattr(env, "_sim_steps", -1)),
           "elapsed_s": round(time.time() - t0, 2)}
    if ver is not None:
        out["verifier_retries_used"] = ver.retries_used_episode
        out["verifier_calls"] = len(ver.results)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--targets", type=int, default=20)
    ap.add_argument("--tol-mm", type=float, default=5.0)
    ap.add_argument("--tol-deg", type=float, default=2.0)
    ap.add_argument("--hold-s", type=float, default=0.2)
    ap.add_argument("--out", default="out/metrics.json")
    ap.add_argument("--logdir", default="out/metrics_logs")
    ap.add_argument("--static", action="store_true",
                    help="also re-run the static gate stage as a fidelity check")
    a = ap.parse_args()

    os.makedirs(a.logdir, exist_ok=True)
    rep = {
        "harness": os.path.join(HARNESS_DIR, "measure.py"),
        "thresholds": {"tol_mm": a.tol_mm, "tol_deg": a.tol_deg,
                       "hold_s": a.hold_s},
        "recovery_budget": {
            "max_retries_per_call": RECOVERY_MAX_RETRIES_PER_CALL,
            "max_retries_per_episode": RECOVERY_MAX_RETRIES_PER_EPISODE,
            "default": "OFF"},
        "seed": a.seed, "targets": a.targets,
    }
    if a.static:
        cfg, env, ik, arm, HOME, ROBOT = measure.build(a.seed)
        rows = measure.run_static(cfg, env, ik, arm, HOME, 30, a.seed)
        reph = [r for r in rows if r["kind"] == "reachable"]
        neg = [r for r in rows if r["kind"] == "unreachable"]
        rep["static_fidelity"] = {
            "reachable_n": len(reph),
            "reachable_accepted": sum(1 for r in reph if r["gate_accepted"]),
            "unreachable_n": len(neg),
            "unreachable_correctly_refused": sum(1 for r in neg
                                                 if not r["gate_accepted"])}
    for mode in ("off_plain", "off_verified", "on_verified"):
        lp = os.path.join(a.logdir, "dynamic_%s.jsonl" % mode)
        if os.path.exists(lp):
            os.remove(lp)
        rep[mode] = run_arm(a.seed, a.targets, a.tol_mm, a.tol_deg, a.hold_s,
                            mode, log_path=lp if mode != "off_plain" else None)
        print("DONE", mode, json.dumps(rep[mode]["summary"]), flush=True)

    # --- fidelity: wrapping with recovery OFF must change nothing ---------- #
    a_rows = [{k: v for k, v in r.items()} for r in rep["off_plain"]["rows"]]
    b_rows = [{k: v for k, v in r.items()} for r in rep["off_verified"]["rows"]]
    diffs = []
    for ra, rb in zip(a_rows, b_rows):
        for k in sorted(set(ra) | set(rb)):
            if ra.get(k) != rb.get(k):
                diffs.append({"target": ra.get("target"), "field": k,
                              "off_plain": ra.get(k), "off_verified": rb.get(k)})
    rep["neutrality_check"] = {
        "off_plain_equals_off_verified": not diffs,
        "differences": diffs[:40],
        "scene_identical": rep["off_plain"]["scene"] == rep["off_verified"]["scene"],
    }
    rep["recovery_effect"] = _pairstats(rep["off_verified"]["rows"],
                                        rep["on_verified"]["rows"])
    with open(a.out, "w") as fh:
        json.dump(rep, fh, indent=1, default=str)
    print("WROTE", a.out)
    print("NEUTRAL", rep["neutrality_check"]["off_plain_equals_off_verified"])
    print("OFF", json.dumps(rep["off_verified"]["summary"]))
    print("ON ", json.dumps(rep["on_verified"]["summary"]))
    print("EFFECT", json.dumps({k: v for k, v in rep["recovery_effect"].items()
                                if k != "err_delta_mm"}))
    print("STEPS off/on", rep["off_verified"]["sim_steps"],
          rep["on_verified"]["sim_steps"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
