"""practice_worker.py - on-policy LIBERO-Long practice with boundary-triggered branching.

For each episode the worker runs pi on Long states 40-49, records every trigger (state, time,
greedy chunk, image), and, if the episode FAILED, branches M=4 corrective chunks from each trigger
to episode outcome. A correction is admitted iff the arm's own continuation fails (true for every
trigger of a failed episode) and at least `margin` correctives succeed. Corrections are kept as
(normalised 16x7 action chunk, trigger image) for the slow loop.

The fast loop updates harness parameters every 20 episodes from this worker's admission statistics.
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
from experiments.robot.robot_utils import set_seed_everywhere

DEFAULT_PARAMS = {"stride": 4, "margin": 1, "switch": 0.7, "horizon": 16, "version": 0}


def ep_list(n_workers, worker, n_ep=200):
    """200 episodes = rep 0,1 x task 0-9 x state 40-49, split into contiguous blocks."""
    all_eps = []
    for rep in range(n_ep // 100):
        for task in range(10):
            for st in range(40, 50):
                all_eps.append((rep, task, st))
    per = n_ep // n_workers
    return all_eps[worker * per:(worker + 1) * per]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--round", type=int, required=True)
    ap.add_argument("--worker", type=int, required=True)
    ap.add_argument("--n_workers", type=int, default=4)
    ap.add_argument("--n_ep", type=int, default=200)
    ap.add_argument("--out", required=True)
    ap.add_argument("--params", default="")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    params = dict(DEFAULT_PARAMS)
    if args.params and os.path.exists(args.params):
        params.update(json.load(open(args.params)))
    plog = open(os.path.join(args.out, "params_worker%d.jsonl" % args.worker), "a")
    plog.write(json.dumps({"event": "start", "params": params}) + "\n"); plog.flush()

    t0 = time.time()
    runner = RL.Runner(args.ckpt)
    print(json.dumps({"event": "loaded", "s": round(time.time() - t0, 1)}), flush=True)

    suite = benchmark.get_benchmark_dict()["libero_10"]()
    episodes = ep_list(args.n_workers, args.worker, args.n_ep)
    ep_f = open(os.path.join(args.out, "episodes_w%d.jsonl" % args.worker), "a")
    tr_f = open(os.path.join(args.out, "triggers_w%d.jsonl" % args.worker), "a")
    corr_imgs, corr_acts, corr_meta = [], [], []

    ep_success_window, ep_trig_window, ep_adm_window = [], [], []
    env, task_desc, cur_task = None, None, -1

    for k, (rep, task, st) in enumerate(episodes):
        if task != cur_task:
            if env is not None:
                try:
                    env.close()
                except Exception:
                    pass
            task_obj = suite.get_task(task)
            env, task_desc = RL.get_libero_env(task_obj, "openvla", resolution=256)
            cur_task = task
        init_states = suite.get_task_init_states(task)
        state0 = init_states[st]
        ep_seed = args.seed * 100000 + task * 1000 + st
        set_seed_everywhere(ep_seed)
        env.reset()
        obs = env.set_init_state(state0)
        t = 0
        for _ in range(RL.NUM_WAIT):
            obs, _, _, _ = env.step(get_libero_dummy_action("openvla")); t += 1

        trig = []
        success = False
        b = 0
        max_t = RL.MAX_STEPS + RL.NUM_WAIT
        while t < max_t:
            env_acts, pred, img = runner.act_chunk(obs, task_desc)
            b += 1
            is_trig = (b % int(params["stride"]) == 0)
            state = env.get_sim_state() if is_trig else None
            if is_trig:
                trig.append({"b": b, "t": int(t), "state": state, "pred": pred.copy(), "img": img.copy()})
            progress = t / float(max_t)
            n_exec = int(params["horizon"]) if progress < float(params["switch"]) else min(8, int(params["horizon"]))
            for a in env_acts[:n_exec]:
                obs, _, done, _ = env.step(RL.proc_action(a).tolist())
                t += 1
                if done:
                    success = True
                    break
                if t >= max_t:
                    break
            if success or t >= max_t:
                break

        n_verified = n_admitted = n_valid = 0
        if not success and trig:
            for tg in trig:
                n_succ = 0
                first = None
                for m in range(RL.M_BRANCH):
                    seed = RL.trigger_seed(args.round, rep * 1000 + task * 10 + st, tg["b"], m)
                    cand = tg["pred"] + RL.smooth_noise(seed)
                    n_valid += int(RL.validity(cand))
                    ok, tend = RL.run_branch(runner, env, task_desc, tg["state"], tg["t"], cand)
                    if ok:
                        n_succ += 1
                        if first is None:
                            first = (m, cand)
                n_verified += 1
                admit = bool(n_succ >= int(params["margin"]))
                if admit:
                    n_admitted += 1
                    corr_imgs.append(tg["img"])
                    corr_acts.append(first[1].astype(np.float32))
                    corr_meta.append({"ep": rep * 1000 + task * 10 + st, "task": task, "state": st,
                                      "b": tg["b"], "t": tg["t"], "m": first[0], "n_succ": n_succ})
                tr_f.write(json.dumps({"round": args.round, "worker": args.worker,
                                       "ep": rep * 1000 + task * 10 + st, "task": task, "state": st,
                                       "b": tg["b"], "t": tg["t"], "n_succ": n_succ,
                                       "margin": int(params["margin"]), "admitted": admit,
                                       "stride": int(params["stride"])}) + "\n")
            tr_f.flush()

        rec = {"round": args.round, "worker": args.worker, "ep": rep * 1000 + task * 10 + st,
               "rep": rep, "task": task, "state": st, "success": bool(success), "n_env_steps": int(t),
               "n_triggers": len(trig), "n_verified": n_verified, "n_admitted": n_admitted,
               "n_valid": n_valid, "wall_s": round(time.time() - t0, 1),
               "stride": int(params["stride"]), "margin": int(params["margin"]),
               "horizon": int(params["horizon"]), "switch": float(params["switch"])}
        ep_f.write(json.dumps(rec) + "\n"); ep_f.flush()

        ep_success_window.append(int(success)); ep_trig_window.append(n_verified); ep_adm_window.append(n_admitted)
        if (k + 1) % 20 == 0:
            ver = sum(ep_trig_window); adm = sum(ep_adm_window)
            rate = adm / max(1, ver)
            old = dict(params)
            if rate < 0.01:
                params["stride"] = max(2, int(params["stride"]) // 2)
                params["margin"] = 1
            elif rate > 0.05:
                params["stride"] = min(8, int(params["stride"]) * 2)
                params["margin"] = 2
            succ = float(np.mean(ep_success_window)) if ep_success_window else 0.0
            if succ < 0.2:
                params["switch"] = max(0.4, float(params["switch"]) - 0.1)
            elif succ > 0.6:
                params["switch"] = min(0.9, float(params["switch"]) + 0.1)
            params["version"] += 1
            plog.write(json.dumps({"event": "update", "after_ep": k + 1, "rate": rate,
                                   "succ": succ, "old": old, "new": dict(params)}) + "\n"); plog.flush()
            ep_success_window, ep_trig_window, ep_adm_window = [], [], []

    if corr_imgs:
        np.savez_compressed(os.path.join(args.out, "corrections_w%d.npz" % args.worker),
                            imgs=np.stack(corr_imgs).astype(np.uint8),
                            acts=np.stack(corr_acts).astype(np.float32),
                            meta=json.dumps(corr_meta))
    print(json.dumps({"event": "done", "episodes": len(episodes), "corrections": len(corr_imgs),
                      "wall_min": round((time.time() - t0) / 60, 1)}), flush=True)


if __name__ == "__main__":
    main()