"""probe0.py - verify the facts the RSI loop will be built on, before writing any code.

1. LIBERO-Long init-state count per task (the pilot grid 40-59 is impossible if it is 50).
2. The archived baseline: 500 keys, 258 successes, per-task.
3. The archived champion (step_25000) 500 records: 382 successes, and its score on the
   pilot grid states 40-49 (the expected Stage-0 number), per task and per state band.
4. The champion checkpoint payload (keys, config, optimizer present).
5. Host capacity.
"""
import glob
import json
import os
import sys

sys.path.insert(0, "/data2/cjtest_beat/repos/LIBERO")
sys.path.insert(0, "/data2/cjtest_beat/repos/openvla")

OUT = {}


def main():
    from libero.libero import benchmark

    bd = benchmark.get_benchmark_dict()
    suite = bd["libero_10"]()
    shapes = []
    for t in range(suite.n_tasks):
        st = suite.get_task_init_states(t)
        shapes.append(tuple(st.shape))
    OUT["n_tasks"] = suite.n_tasks
    OUT["init_shapes"] = [list(s) for s in shapes]
    print("n_tasks", suite.n_tasks, "init shapes", set(shapes))

    # ---- archived baseline ----
    ba = json.load(open("/data2/cjtest_beat/oft/res/base_archive.json"))
    bs = ba["base_succ"]
    keys = sorted(bs)
    OUT["base_n"] = len(keys)
    OUT["base_succ"] = int(sum(bool(v) for v in bs.values()))
    print("base archive keys", len(keys), "success", OUT["base_succ"])
    for t in range(10):
        kk = [k for k in keys if int(k.split(",")[0]) == t]
        print(f"  task{t} n={len(kk)} succ={sum(bool(bs[k]) for k in kk)}")

    # ---- archived champion records ----
    recs = {}
    for f in sorted(glob.glob("/data2/cjtest_beat/oft/logs/diag_full500__t*.jsonl")):
        for line in open(f):
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            recs[(int(r["task_id"]), int(r["episode_idx"]))] = r
    OUT["champ_n"] = len(recs)
    OUT["champ_succ"] = int(sum(bool(r["success"]) for r in recs.values()))
    print("champion records", len(recs), "success", OUT["champ_succ"])
    # pilot grid = states 40-49 on all 10 tasks
    pk = [(t, e) for t in range(10) for e in range(40, 50)]
    OUT["pilot_n"] = len(pk)
    OUT["pilot_champ"] = int(sum(bool(recs[k]["success"]) for k in pk))
    OUT["pilot_base"] = int(sum(bool(bs[f"{k[0]},{k[1]}"]) for k in pk))
    print(f"pilot grid states 40-49: champ {OUT['pilot_champ']}/100  base {OUT['pilot_base']}/100")
    per_task = {}
    for t in range(10):
        c = sum(bool(recs[(t, e)]["success"]) for e in range(40, 50))
        b = sum(bool(bs[f"{t},{e}"]) for e in range(40, 50))
        per_task[t] = {"champ": c, "base": b}
        print(f"  task{t} champ {c}/10 base {b}/10")
    OUT["pilot_per_task"] = per_task
    # bands on the 500
    bands = {}
    for name, lo, hi in [("0-9", 0, 10), ("10-39", 10, 40), ("40-49", 40, 50)]:
        kk = [(t, e) for t in range(10) for e in range(lo, hi)]
        c = sum(bool(recs[k]["success"]) for k in kk)
        b = sum(bool(bs[f"{k[0]},{k[1]}"]) for k in kk)
        bands[name] = {"n": len(kk), "champ": c, "base": b}
        print(f"  band {name}: n={len(kk)} champ {c} base {b}")
    OUT["bands"] = bands
    w = [recs[k]["wall_s"] for k in recs]
    OUT["champ_wall_mean_s"] = float(sum(w) / len(w))
    OUT["champ_gpu_h"] = float(sum(w) / 3600.0)
    print(f"champion wall/episode mean {OUT['champ_wall_mean_s']:.1f}s total {OUT['champ_gpu_h']:.2f} GPU-h")

    # ---- checkpoint payload ----
    import torch

    ck = torch.load("/data2/cjtest_beat/oft/ckpt/step_25000.pt", map_location="cpu",
                    weights_only=False)
    OUT["ckpt_keys"] = sorted(ck.keys())
    OUT["ckpt_step"] = ck.get("step")
    OUT["ckpt_config"] = ck.get("config")
    OUT["ckpt_has_opt"] = "optimizer" in ck
    OUT["head_shapes"] = {k: list(v.shape) for k, v in ck["head"].items()}
    print("ckpt", OUT["ckpt_step"], OUT["ckpt_config"], "opt", OUT["ckpt_has_opt"])
    print("head", OUT["head_shapes"])

    # ---- host ----
    OUT["loadavg"] = list(os.getloadavg())
    mi = {}
    for line in open("/proc/meminfo"):
        k, v = line.split(":")[0], line.split()[1]
        mi[k] = int(v) // 1024
    OUT["mem_gb"] = {"total": mi["MemTotal"], "available": mi["MemAvailable"]}
    print("load", OUT["loadavg"], "mem GB", OUT["mem_gb"])

    json.dump(OUT, open("/data2/cjtest_beat/rsi/res/probe0.json", "w"), indent=1)
    print("wrote res/probe0.json")


if __name__ == "__main__":
    main()
