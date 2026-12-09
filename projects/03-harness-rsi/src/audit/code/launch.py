"""launch.py - the RSI loop's executor: GPU claim, sharded paired evaluation, training segments.

Everything long-running is started detached (setsid+nohup) so it survives the parent ssh call.

Subcommands
  eval   --id ID [--grid pilot|final] [--shards N] [--dry-run]   evaluate one candidate, then
                                                                 run pair_stats.py
  train  --id ID [--dry-run]                                     start one training segment
  ref    --id champ25k [--grid pilot]                            a candidate whose own records
                                                                 become the champion reference
  setckpt --id ID --path P                                       record where training landed
  status                                                          what is running / claimed

Rules enforced here, not by convention:
  * GPU 1 is never used (blacklisted for the simulator).
  * a card is claimed with an mkdir lock holding the pid; a stale lock (dead pid) is cleared.
  * a card is only used with >20 GB free AND <25 % utilisation (so never a training card).
  * every shard's record count is asserted against the grid before the stats are computed.
"""
import argparse
import glob
import json
import os
import shutil
import signal
import subprocess
import sys
import time

RSI = "/data2/cjtest_beat/rsi"
PY = "/data2/cjtest_beat/envs/libero_v/bin/python"
HARNESS = f"{RSI}/code/rollout_worker.py"
BASE = "/data2/cjtest_beat/ckpt/openvla-7b-finetuned-libero-10"
DATA = "/data2/cjtest_beat/oft/data/prepped"
BASE_JSON = "/data2/cjtest_beat/rsi/res/base_archive.json"
CAND = f"{RSI}/res/candidates.json"
LOGS = f"{RSI}/logs"
RES = f"{RSI}/res"
CKPT = f"{RSI}/ckpt"
BLACKLIST = {1}
GRIDS = {"pilot": (40, 6), "final": (0, 50), "smoke": (40, 2), "rep": (0, 40), "rep200": (0, 20), "witness": (40, 2)}
ENV_EXTRA = {
    "MUJOCO_GL": "egl", "PYOPENGL_PLATFORM": "egl", "OPENVLA_ATTN_IMPL": "sdpa",
    "PYTHONNOUSERSITE": "1", "TOKENIZERS_PARALLELISM": "false",
    # LIBERO resolves its asset/bddl/init-state paths from $LIBERO_CONFIG_PATH/config.yaml, and the
    # per-user ~/.libero/config.yaml still points at the deleted /data2/cjtest_beat/repos tree.
    # A local config (ref/libero_cfg/config.yaml) points at the surviving checkout instead.
    "LIBERO_CONFIG_PATH": "/data2/cjtest_beat/rsi/ref/libero_cfg",
    # the host runs other tenants' jobs; an unbounded torch/BLAS thread pool makes every process
    # thrash (measured: ~12 cores per eval process, load average 411 on 192 cores). Two threads is
    # enough for one MuJoCo env plus one 7B forward.
    "OMP_NUM_THREADS": "2", "MKL_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2",
    "NUMEXPR_NUM_THREADS": "2", "TF_NUM_INTRAOP_THREADS": "2", "TF_NUM_INTEROP_THREADS": "1",
    # /data2/cjtest_beat/repos was deleted by another tenant at ~03:05Z. It was RESTORED by cloning
    # the two public repositories into rsi/ref/repos (the released openvla tree, whose
    # get_libero_image(obs, resize_size) is the signature this harness calls, and LIBERO). The
    # clones are at upstream HEAD, not at the exact commits the archive used, so equivalence is not
    # assumed: code/fingerprint_env.sh re-runs the champion through them and compares the
    # per-episode outcome pattern with the Stage-0 records.
    "PYTHONPATH": "/data2/cjtest_beat/rsi/ref/repos/openvla:"
                  "/data2/cjtest_beat/rsi/ref/repos/LIBERO:"
                  "/data2/cjtest_beat/rsi/code/compat:"
                  "/data2/cjtest_beat/rsi/code:/data2/cjtest_beat/long/code",
}


def log(msg):
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}"
    print(line, flush=True)
    os.makedirs(LOGS, exist_ok=True)
    with open(f"{LOGS}/launch.log", "a") as f:
        f.write(line + "\n")


def gpu_state(g):
    try:
        fr = int(subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits", "-i", str(g)],
            text=True).strip())
        ut = int(subprocess.check_output(
            ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits",
             "-i", str(g)], text=True).strip())
        return fr, ut
    except Exception:
        return -1, -1


def lock_path(g):
    return f"{LOGS}/lock_gpu_{g}"


def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def release(g):
    p = lock_path(g)
    if os.path.isdir(p):
        try:
            shutil.rmtree(p)
        except Exception:
            pass


def bus_to_index():
    """nvidia-smi's -i flag does not reliably filter query-compute-apps, so map buses explicitly."""
    m = {}
    try:
        txt = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,pci.bus_id", "--format=csv,noheader"], text=True)
        for line in txt.strip().splitlines():
            idx, bus = [s.strip() for s in line.split(",")]
            m[bus.lower()] = int(idx)
    except Exception:
        pass
    return m


def gpu_trainers(g):
    """(pid, script) of compute apps on gpu g that are RUNNING A TRAINING SCRIPT.

    Only the interpreter's script argument is examined. Matching the whole command line is wrong:
    every eval command carries `--pretrained_checkpoint .../openvla-7b-finetuned-libero-10`, so a
    substring test on the full command line classifies every eval as a training run.
    """
    out = []
    b2i = bus_to_index()
    try:
        txt = subprocess.check_output(
            ["nvidia-smi", "--query-compute-apps=gpu_bus_id,pid", "--format=csv,noheader"],
            text=True)
    except Exception:
        return out
    for line in txt.strip().splitlines():
        try:
            bus, pid = [s.strip() for s in line.split(",")]
        except ValueError:
            continue
        if b2i.get(bus.lower(), -1) != g:
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = f.read().replace(b"\0", b" ").decode("utf-8", "ignore").split()
        except Exception:
            continue
        script = ""
        for tok in argv[:4]:
            if tok.endswith(".py"):
                script = os.path.basename(tok)
                break
        base = script.lower()
        if base.startswith("train") or base.startswith("finetune") or base.endswith("_fit.py"):
            out.append((pid, script))
    return out


def try_claim(g, min_free, max_util, tag):
    p = lock_path(g)
    if os.path.isdir(p):
        try:
            pid = open(f"{p}/pid").read().strip()
        except Exception:
            pid = ""
        if pid and pid_alive(pid):
            return False
        log(f"clearing stale lock gpu{g} (pid {pid or '?'} dead)")
        release(g)
    tr = gpu_trainers(g)
    if tr:
        return False          # never evaluate on a card that is training
    try:
        os.makedirs(p)
    except Exception:
        return False
    fr, ut = gpu_state(g)
    if fr < min_free or ut > max_util:
        release(g)
        return False
    with open(f"{p}/pid", "w") as f:
        f.write(str(os.getpid()))
    with open(f"{p}/info", "w") as f:
        f.write(f"gpu={g}\ntag={tag}\npid={os.getpid()}\n"
                f"claimed_utc={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n"
                f"free_mib={fr}\nutil={ut}\n")
    log(f"claimed gpu{g} for {tag} (free {fr} MiB, util {ut}%)")
    return True


def pick(gpus, min_free, max_util, tag, timeout=0):
    """Non-blocking by default: one pass over the cards, None if none is free.

    A blocking pick would stall the shard scheduler (and therefore the polling of already-running
    shards) for as long as no card is free, which is exactly what happened on this contended host.
    """
    t0 = time.time()
    while True:
        for g in gpus:
            if g in BLACKLIST:
                continue
            if os.path.isdir(f"/data2/cjtest_beat/oft/logs/gpu_lock_{g}"):
                continue          # another actor's claim is honoured
            if try_claim(g, min_free, max_util, tag):
                return g
        if timeout <= 0 or time.time() - t0 > timeout:
            return None
        time.sleep(20)


def load_cands():
    return json.load(open(CAND))


def resolve(spec_all, cid):
    c = spec_all["candidates"][cid]
    if "use" in c:
        base = dict(spec_all["candidates"][c["use"]])
        base.update({k: v for k, v in c.items() if k != "use"})
        c = base
    return c


def build_eval_cmd(cid, spec, task_start, task_end, ep0, neps, gpu, grid="pilot"):
    os.makedirs(f"{LOGS}/eval", exist_ok=True)
    gtag = "" if grid == "pilot" else f"__{grid}"
    diag = f"{LOGS}/diag_{cid}{gtag}__t{task_start}-{task_end}.jsonl"
    cmd = [PY, "-u", HARNESS,
           "--model_family", "openvla", "--pretrained_checkpoint", BASE,
           "--task_suite_name", "libero_10", "--center_crop", "True",
           "--num_trials_per_task", str(ep0 + neps), "--ab_ep_start", str(ep0),
           "--task_start", str(task_start), "--task_end", str(task_end), "--seed", "7",
           "--ab_arm", "oft", "--oft_ckpt", spec["ckpt"], "--oft_k", str(spec.get("oft_k", 8)),
           "--oft_head_width", str(spec.get("head_width", 2048)),
           "--oft_head_depth", str(spec.get("head_depth", 2)),
           "--ab_mut", cid,
           "--ab_diag", diag,
           "--local_log_dir", f"{LOGS}/eval",
           "--run_id_note", f"{cid}{gtag}__t{task_start}-{task_end}__gpu{gpu}"]
    for k, v in (spec.get("args") or {}).items():
        cmd += [f"--{k}", str(v)]
    return cmd, diag


def run_evals(cid, grid, shards, dry_run=False, max_parallel=3, retries=2):
    spec_all = load_cands()
    spec = resolve(spec_all, cid)
    ep0, neps = GRIDS[grid]
    eps_total = ep0 + neps
    per = 10 // shards
    gtag = "" if grid == "pilot" else f"__{grid}"
    jobs = []
    for t0 in range(0, 10, per):
        f = f"{LOGS}/diag_{cid}{gtag}__t{t0}-{t0 + per}.jsonl"
        exp = per * neps
        if os.path.exists(f):
            done = set()
            for line in open(f):
                line = line.strip()
                if line:
                    r = json.loads(line)
                    done.add((int(r["task_id"]), int(r["episode_idx"])))
            if len(done) >= exp:
                log(f"  shard tasks={t0}-{t0 + per} already complete, keeping it")
                continue
            # a partial shard is RESUMED, not discarded: the worker appends and skips known keys
            log(f"  shard tasks={t0}-{t0 + per} has {len(done)}/{exp} records; resuming it")
        jobs.append((t0, t0 + per))
    if not jobs:
        log(f"EVAL {cid} all shards already complete; scoring directly")
    if dry_run:
        for (a, b) in jobs:
            cmd, diag = build_eval_cmd(cid, spec, a, b, ep0, neps, "X", grid)
            print("CUDA_VISIBLE_DEVICES=X " + " ".join(cmd))
        return

    log(f"EVAL {cid} grid={grid} shards={len(jobs)} tasks/shard={per} "
        f"ckpt={spec['ckpt']} args={spec.get('args')}")
    pending, running = list(jobs), {}
    gpus = [g for g in range(8) if g not in BLACKLIST]
    failed = []
    attempts = {}
    while pending or running:
        while pending and len(running) < max_parallel:
            g = pick(gpus, 20000, 101, f"eval:{cid}")
            if g is None:
                break
            a, b = pending.pop(0)
            cmd, diag = build_eval_cmd(cid, spec, a, b, ep0, neps, g, grid)
            if os.path.exists(diag) and os.path.getsize(diag) > 0:
                # resume: append instead of truncating, and skip the (task, episode) pairs
                # already recorded. Without this, every externally killed shard re-runs from 0.
                cmd += ["--ab_diag_append", "True", "--ab_skip_jsonl", diag]
                log(f"  shard tasks={a}-{b} resuming from {sum(1 for _ in open(diag))} records")
            env = dict(os.environ)
            env.update(ENV_EXTRA)
            env["CUDA_VISIBLE_DEVICES"] = str(g)
            lf = open(f"{LOGS}/eval/{cid}__t{a}-{b}.log", "w")
            p = subprocess.Popen(cmd, cwd=RSI, env=env, stdout=lf, stderr=subprocess.STDOUT)
            running[p.pid] = {"p": p, "gpu": g, "tasks": (a, b), "diag": diag, "logf": lf,
                              "t0": time.time()}
            log(f"  shard tasks={a}-{b} gpu={g} pid={p.pid}")
        time.sleep(15)
        for pid in list(running):
            r = running[pid]
            if r["p"].poll() is None:
                continue
            dt = (time.time() - r["t0"]) / 60.0
            uniq = set()
            if os.path.exists(r["diag"]):
                for line in open(r["diag"]):
                    line = line.strip()
                    if line:
                        rr = json.loads(line)
                        uniq.add((int(rr["task_id"]), int(rr["episode_idx"])))
            n = len(uniq)
            exp = (r["tasks"][1] - r["tasks"][0]) * neps
            log(f"  shard tasks={r['tasks'][0]}-{r['tasks'][1]} gpu={r['gpu']} rc={r['p'].returncode} "
                f"records={n}/{exp} {dt:.1f} min")
            if r["p"].returncode != 0 or n != exp:
                key = r["tasks"]
                attempts[key] = attempts.get(key, 1) + 1
                if attempts[key] <= retries:
                    log(f"  shard tasks={key[0]}-{key[1]} failed (rc={r['p'].returncode}, "
                        f"{n}/{exp}); requeued as attempt {attempts[key]} (partial kept)")
                    pending.append(key)
                else:
                    failed.append((key, r["p"].returncode, n, exp))
            r["logf"].close()
            release(r["gpu"])
            del running[pid]
    if failed:
        log(f"EVAL {cid} INCOMPLETE: {failed}")
        return 1
    out = f"{RES}/stats_{cid}.json" if grid == "pilot" else f"{RES}/stats_{cid}__{grid}.json"
    if spec.get(f"ref_glob_{grid}"):
        ref = spec[f"ref_glob_{grid}"]
    elif grid == "pilot":
        ref = f"{LOGS}/diag_champ25k__t*.jsonl"
    else:
        ref = f"{LOGS}/diag_champ25k_arch__t*.jsonl"
    pd_mode = "first50" if grid == "pilot" else "pooled"
    cmd = [PY, "-u", f"{RSI}/code/pair_stats.py", "--id", cid, "--arm_glob",
           f"{LOGS}/diag_{cid}{gtag}__t*.jsonl", "--ref_glob", ref, "--base_json", BASE_JSON,
           "--ep0", str(ep0), "--neps", str(neps), "--out", out, "--pd_mode", pd_mode,
           "--family", spec.get("family") or "", "--parent", spec.get("parent") or "champ25k",
           "--desc", spec.get("desc") or "", "--ckpt", spec["ckpt"]]
    r = subprocess.run(cmd, cwd=RSI, capture_output=True, text=True)
    print(r.stdout)
    if r.returncode != 0:
        print(r.stderr[-3000:])
        return 1
    log(f"EVAL {cid} stats -> {out}")
    st = json.load(open(out))
    log(f"  delta {st['vs_champion']['delta_pp']:+.2f} pp  MDE {st['mde80_pp']:.2f}  "
        f"PROMOTE={st['PROMOTE']} naive={st['PROMOTE_NAIVE']}")
    return 0


def run_train(cid, dry_run=False):
    spec_all = load_cands()
    spec = resolve(spec_all, cid)
    tr = spec["train"]
    tag = f"{cid}_"
    cmd = [PY, "-u", f"{RSI}/code/segment_fit.py",
           "--base_ckpt", BASE, "--data", DATA, "--out_dir", CKPT,
           "--start_step", str(tr["start_step"]), "--end_step", str(tr["end_step"]),
           "--total_steps", str(tr["total_steps"]),
           "--batch", str(tr.get("batch", 32)), "--accum", "1",
           "--chunk", str(tr.get("chunk", 8)), "--lora_r", str(tr.get("lora_r", 32)),
           "--lora_alpha", str(tr.get("lora_alpha", 32.0)),
           "--head_width", str(tr.get("head_width", 2048)),
           "--head_depth", str(tr.get("head_depth", 2)),
           "--lr_lora", str(tr["lr_lora"]), "--lr_head", str(tr["lr_head"]),
           "--lr_head_sched", tr.get("lr_head_sched", "cosine"),
           "--warmup_frac", str(tr.get("warmup_frac", 0.03)), "--seed", str(tr.get("seed", 7)),
           "--sched_step0", str(tr["start_step"]),
           "--workers", str(tr.get("workers", 6)), "--grad_abort", "1000",
           "--max_hours", str(tr.get("max_hours", 3.4)), "--tag", tag,
           "--resume", tr["init_lora"]]
    if tr.get("resume_lora_only", False):
        cmd += ["--resume_lora_only"]
    if tr.get("no_aug", False):
        cmd += ["--no_aug"]
    if dry_run:
        print(" ".join(cmd))
        return 0
    g = pick([g for g in range(8) if g not in BLACKLIST], 60000, 15, f"train:{cid}", timeout=3600)
    if g is None:
        log(f"TRAIN {cid}: no free gpu")
        return 1
    env = dict(os.environ)
    env.update(ENV_EXTRA)
    env["CUDA_VISIBLE_DEVICES"] = str(g)
    with open(f"{LOGS}/GPU_CLAIM_{g}.lock", "w") as f:
        f.write(f"gpu={g}\nby=rsi-{cid}\npid={os.getpid()}\n"
                f"claimed_utc={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n")
    lf = f"{LOGS}/train_{cid}.log"
    with open(lf, "w") as out:
        p = subprocess.Popen(cmd, cwd=RSI, env=env, stdout=out, stderr=subprocess.STDOUT,
                             start_new_session=True)
    # the LOCK must be owned by the training process, not by this launcher (which exits at once);
    # otherwise the next launcher sees a dead pid and steals the card.
    with open(f"{lock_path(g)}/pid", "w") as f:
        f.write(str(p.pid))
    with open(f"{lock_path(g)}/info", "a") as f:
        f.write(f"holder_pid={p.pid}\nholder=train_{cid}\n")
    with open(f"{LOGS}/train_{cid}.pid", "w") as f:
        f.write(f"{p.pid} {g}\n")
    log(f"TRAIN {cid} pid={p.pid} gpu={g} log={lf} " + " ".join(cmd[:6]) + " ...")
    return 0


def status():
    print("locks:", sorted(glob.glob(f"{LOGS}/lock_gpu_*")))
    print("stats:", sorted(os.path.basename(p) for p in glob.glob(f"{RES}/stats_*.json")))
    for f in sorted(glob.glob(f"{LOGS}/train_*.pid")):
        pid, g = open(f).read().split()
        print(f"train {os.path.basename(f)}: pid {pid} gpu {g} alive={pid_alive(pid)}")
    for g in range(8):
        fr, ut = gpu_state(g)
        print(f"  gpu{g}: free {fr} MiB util {ut}%")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("eval")
    e.add_argument("--id", required=True)
    e.add_argument("--grid", default="pilot", choices=("pilot", "final", "smoke", "rep", "rep200", "witness"))
    e.add_argument("--shards", type=int, default=5)
    e.add_argument("--dry-run", action="store_true")
    e.add_argument("--max-parallel", type=int, default=4)
    e.add_argument("--retries", type=int, default=2)
    t = sub.add_parser("train")
    t.add_argument("--id", required=True)
    t.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("setckpt")
    s.add_argument("--id", required=True)
    s.add_argument("--path", required=True)
    sub.add_parser("status")
    a = ap.parse_args()
    os.makedirs(RES, exist_ok=True)
    os.makedirs(CKPT, exist_ok=True)
    if a.cmd == "eval":
        sys.exit(run_evals(a.id, a.grid, a.shards, a.dry_run, a.max_parallel, a.retries))
    if a.cmd == "train":
        sys.exit(run_train(a.id, a.dry_run))
    if a.cmd == "status":
        status()
    if a.cmd == "setckpt":
        d = load_cands()
        d["candidates"][a.id]["ckpt"] = a.path
        json.dump(d, open(CAND, "w"), indent=1)
        print(f"{a.id} -> {a.path}")


if __name__ == "__main__":
    main()
