"""eval_oft.py - chunked OFT policy evaluation, same conventions as run_long_ab_oft.py.

Used for (a) the Spatial guard panel and (b) the PRO-600 held-out evaluation.
"""
import argparse
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")
import rsi_lib as RL
from libero.libero import benchmark
from experiments.robot.libero.libero_utils import get_libero_dummy_action
from experiments.robot.robot_utils import set_seed_everywhere

MAX_STEPS = {"libero_spatial": 220, "libero_object": 280, "libero_goal": 300,
             "libero_10": 520, "libero_90": 400}


def max_steps_for(suite):
    if suite.startswith("libero_10_"):
        return 520
    return MAX_STEPS.get(suite, 520)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--suite", required=True)
    ap.add_argument("--task_start", type=int, default=0)
    ap.add_argument("--task_end", type=int, default=10)
    ap.add_argument("--state_start", type=int, default=0)
    ap.add_argument("--state_end", type=int, default=50)
    ap.add_argument("--chunk", type=int, default=16)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default="")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    ms = max_steps_for(args.suite)
    suite = benchmark.get_benchmark_dict()[args.suite]()
    t0 = time.time()
    runner = RL.Runner(args.ckpt, chunk=args.chunk)
    print(json.dumps({"event": "loaded", "s": round(time.time() - t0, 1)}), flush=True)

    outf = open(args.out, "a")
    n_ep = n_succ = 0
    for task in range(args.task_start, args.task_end):
        task_obj = suite.get_task(task)
        init_states = suite.get_task_init_states(task)
        env, task_desc = RL.get_libero_env(task_obj, "openvla", resolution=256)
        for st in range(args.state_start, args.state_end):
            set_seed_everywhere(args.seed * 100000 + task * 1000 + st)
            env.reset()
            obs = env.set_init_state(init_states[st])
            t = 0
            for _ in range(RL.NUM_WAIT):
                obs, _, _, _ = env.step(get_libero_dummy_action("openvla")); t += 1
            success = False
            nq = 0
            while t < ms + RL.NUM_WAIT:
                env_acts, _, _ = runner.act_chunk(obs, task_desc)
                nq += 1
                for a in env_acts:
                    obs, _, done, _ = env.step(RL.proc_action(a).tolist())
                    t += 1
                    if done:
                        success = True
                        break
                    if t >= ms + RL.NUM_WAIT:
                        break
                if success or t >= ms + RL.NUM_WAIT:
                    break
            n_ep += 1; n_succ += int(success)
            outf.write(json.dumps({"tag": args.tag, "suite": args.suite, "task": task, "state": st,
                                   "success": bool(success), "n_env_steps": int(t),
                                   "n_queries": nq, "ckpt": args.ckpt,
                                   "wall_s": round(time.time() - t0, 1)}) + "\n")
            outf.flush()
        try:
            env.close()
        except Exception:
            pass
        print(json.dumps({"event": "task_done", "task": task, "n": n_ep, "succ": n_succ,
                          "s": round(time.time() - t0, 1)}), flush=True)
    print(json.dumps({"event": "done", "n": n_ep, "succ": n_succ,
                      "rate": round(n_succ / max(1, n_ep), 4),
                      "min": round((time.time() - t0) / 60, 2)}), flush=True)


if __name__ == "__main__":
    main()