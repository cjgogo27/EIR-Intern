# PRE-REGISTRATION — RSI loop on an untouched benchmark

**Written** 2026-10-25T07:50Z (before any production rollout; one 1-episode smoke test was run at
07:36Z on libero_10_lan task 0 state 0 and is declared below and excluded from all analysis).
**Host** r1@203.160.93.78. **Root** /data2/cjtest_method/rsi_loop/.

This document fixes both phases before the first analysis episode. Anything changed later is a
declared deviation in RESULTS.md, timestamped, with the reason.

---

## 0. Why this experiment

The project's claim is that a recursive self-improvement (RSI) loop — practice on a suite with
headroom, verify corrections by branching, admit only strict matched-contrastive successes, update a
LoRA slowly behind a paired guard — improves a VLA policy on a benchmark it has never been evaluated
on. The alternative hypothesis is that the loop is "self-improvement without recursion" (SI, one
gain then a plateau). The experiment is run on an untouched benchmark so that neither the base rate
nor the final rate can have been influenced by any prior RSI work.

---

## 1. PHASE A — base rate on LIBERO-PRO (gate)

### 1.1 Suite choice

**LIBERO-PRO**, official repository `https://github.com/Zxy-MLlab/LIBERO-PRO` (arXiv 2510.03827),
task/init data from `https://huggingface.co/datasets/zhouxueyang/LIBERO-Pro`.

**Suite used: LIBERO-PRO-10x4x15 ("PRO-600")**, defined as

| perturbation | suite name | dimension |
|---|---|---|
| object | `libero_10_object` | manipulated object appearance/scale |
| position | `libero_10_swap` | initial object positions |
| instruction | `libero_10_lan` | paraphrased language |
| task | `libero_10_task` | changed task logic/target |

x 10 `libero_10` tasks x init states **0-14** = **600 episodes**.

Rationale for 600 and for these four families: the cited RSI baseline for LIBERO-PRO is
**49.5% = 297/600**. 600 = 4 data-level perturbations x 10 tasks x 15 states, which is the only
decomposition of 600 that uses exactly the perturbation families the HF release ships as task suites.
The paper's own protocol is 50 episodes/task; that is 2,000 episodes (~48 GPU-h) and is out of
budget. **This is a declared deviation: states 0-14 per (suite, task), not 0-49.**
The fifth published perturbation (`env`, scene replacement) is excluded: the HF release does not ship
`libero_10_env` bddl/init data, it is generated at runtime by rewriting scene assets, and the PRO
README itself warns that environment replacement can move table objects randomly. The `01_*`-`07_*`
visual/camera perturbations are also excluded (not part of the cited 600, and they change the
renderer, which would break the established image path).

### 1.2 Policy and protocol

* Checkpoint: `/data2/cjtest_beat/ckpt/openvla-7b-finetuned-libero-10` (OpenVLA-7B libero-10).
* Arm: `base` = released autoregressive token decode, **K=1 greedy** (`do_sample=False`), i.e. one 7B
  forward per environment step.
* Harness: `code/run_pro_ab.py`, byte-identical to the established OFT instrument
  `/data2/cjtest_beat/oft/code/run_long_ab_oft.py` (sha256 `52cf982b...`) except three declared changes:
  (i) ROOT points at this workspace's vendored `vla_tools`/`oft_lib`; (ii) `max_steps=520` for
  `libero_10_*` suites; (iii) the action un-normalisation key for `libero_10_*` suites is `libero_10`
  (the checkpoint's only `norm_stats` key). Diff recorded in `code/run_pro_ab.diff`.
* Environment: vendored LIBERO at `/data2/cjtest_method/rsi_loop/vendor/LIBERO` (copy of the tested
  `baselines/repos/LIBERO` commit), plus the PRO bddl/init files, plus one declared patch:
  task language is read from the BDDL `:language` field instead of the filename (mandatory for the
  `_lan`/`_task` suites; for all original suites the two are identical). Diff in
  `prereg/libero_patches.diff`.
* `max_steps=520`, `num_steps_wait=10`, `center_crop=True`, image path `get_libero_image` (180-degree
  flip + lanczos 224), per-episode seed `7*100000 + task_id*1000 + episode_idx`, suite task order as
  in the PRO task map.
* GPUs 4,5,6,7 only, one process per card, mandatory thread pinning
  `OMP/MKL/OPENBLAS/NUMEXPR=6`.

### 1.3 Analysis and gate

* Per-episode diag JSONL is the only analysis input: `success`, `n_env_steps`, `wall_s`, suite, task,
  episode state index.
* Base rate = successes / 600 with **Wilson 95% CI**; per-suite and per-task tables; paired by
  `(suite, task, state)` for every later comparison.
* **Gate**: Phase B proceeds iff the overall base rate is **< 85%** (headroom). If >= 85%, stop and
  report that the untouched suite has no headroom (the Spatial situation).
* **Standup budget**: LIBERO-PRO must be stood up and produce a valid episode within 4 GPU-h of
  engineer time; it was stood up in ~0.3 GPU-h (data download 260 KB + registration + one 87 s
  episode). Declared: the smoke episode (07:36Z, `libero_10_lan` task 0 state 0, failed in 530 steps)
  is a pipeline test, not data, and is excluded.

---

## 2. PHASE B — the RSI loop

Only runs if the Phase A gate passes.

### 2.1 Seed policy pi_0

OFT LoRA (r=32, alpha=32) + continuous chunk head, **K=16**, trained from
`openvla-7b-finetuned-libero-10` on LIBERO-Long demonstrations (`/data2/cjtest_beat/oft/data/prepped`,
demos 0-44 of every task) for **5,000 steps** with the established recipe (AdamW, batch 32,
lr_lora 2e-4, lr_head 1e-3, 3% warmup + cosine, seed 7, L1 on normalised actions).
Closed-loop selection is not used (no dev grid budget); the 5,000-step endpoint is the seed.
It is evaluated on the practice env (Long states 40-49) as part of round 1 and on the Phase-A suite.

### 2.2 Practice environment

LIBERO-Long (`libero_10`), tasks 0-9, init states **40-49 only** (100 states). Never states 0-39
(they are not used for any evaluation either: Phase A is a different suite).
Each round = **200 episodes**, sampled deterministically: episode i uses task `i mod 10` and state
`40 + (i // 10) mod 10`, seed `7*100000 + task*1000 + state`. One rollout per episode, on-policy.

### 2.3 Trigger

Policy executes chunks of K=16 actions. A trigger fires at every **4th chunk boundary**
(boundary index 4, 8, 12, ... counting boundaries since the end of `num_steps_wait`). The initial
trigger stride is **4**, and `64 <= t` (no triggers during the 10 dummy wait steps + first chunks).
Boundary triggering is justified by the established fact that staleness magnitude does not predict
failure, so the trigger has no obligation to be magnitude-based.

### 2.4 Verification and admission (strict matched contrastive)

At a trigger with state `s_t` and greedy chunk `A_t` (16x7):

1. Save the MuJoCo/env state (`restore` measured at 4-8 ms).
2. Draw **M=4 corrective chunks** `A_t + eps_m`, `eps_m` a smooth (low-pass over the 16 steps)
   Gaussian perturbation of the normalised action, sigma = 0.05, seed
   `sha(round, episode, trigger, m)` — deterministic and reproducible. (The OFT head is
   deterministic, so the perturbation is the only source of corrective variation; this is a local
   action-space shooting search, and an admitted sample is a policy-improvement target.)
3. Continue each branch **to episode outcome** with the greedy policy from the next chunk boundary,
   with **identical continuation seeds** across the M branches (env seed and any policy randomness).
4. The **own** chunk's continuation is the actual episode rollout from `s_t` (the policy is
   deterministic, so no extra branch is needed; outcomes are cached per trigger).
5. **Admit** the correction iff (own continuation FAILS) AND (at least `margin` correctives SUCCEED).
   `margin` starts at 1. At most one correction is admitted per trigger (lowest m).
   Corrections are **not executed** during data collection: practice stays on-policy, so the own
   continuation remains the episode outcome.
6. `strict admission rate` = admitted triggers / verified triggers. It is reported alongside the
   **validity rate** (deterministic, in-envelope, non-degenerate chunk) whose prior measurement was
   91% — the contrast between 91% and the strict rate is a result.

### 2.5 Fast loop (harness parameters, every 20 episodes)

No weights change. Parameters: trigger stride `s` in {2,4,8}; admission margin `m` in {1,2};
execution horizon `h` in {16,8} with a long-early/short-late schedule (switch at progress 0.7).
Every 20 episodes, from the admission statistics of those 20:
* if strict admission rate < 1%: `s = max(2, s/2)`, `m = 1`;
* if strict admission rate > 5%: `s = min(8, 2s)`, `m = 2`;
* otherwise leave `s`, `m`.
* `h` switches 16 -> 8 at episode progress 0.7; the switch point moves to 0.6 if the last 20
  episodes' success rate < 0.2, and to 0.8 if > 0.6 (one adjustment per 20 episodes, bounded).
Every parameter trajectory is logged to `res/fast_loop.jsonl`.

### 2.6 Slow loop (policy, every 200 episodes)

After each 200-episode practice round: **one LoRA update** (300 AdamW steps, batch 32,
lr_lora 2e-4, cosine within the update, seed 7) on the accumulated admitted corrections, with **20%
demonstration anchor replay** (each batch draws 20% of its samples from the Long demonstration
dataset, 80% from admitted corrections; if fewer than 32 corrections exist the update is skipped and
recorded as `no_update`).

**Guard panel (paired, mandatory before accepting)**: LIBERO-Spatial **tasks 0-4 x states 0-49 =
250 episodes** (published episodes; *not* the Spatial held-out tasks 5-9). Candidate and incumbent
are both evaluated on the same 250 seeds, same harness, K=16, paired by `(task, state)`.
**Accept** the update iff the point estimate of the paired difference is positive AND exact McNemar
p < 0.10. Otherwise **roll back** to the incumbent checkpoint. Every guard result is logged with
b/p/CI. The guard is a safety filter, not a claim.

### 2.7 Evaluation of the loop

Full **PRO-600** after each round, paired by `(suite, task, state)`, K=16 (chunked arm), same seeds.
Round 1: pi_0 vs base and pi_1 vs pi_0. Round 2: pi_2 vs pi_1 (and pi_2 vs base).
`Delta_r = succ(pi_{r+1}) - succ(pi_r)`.

**RSI criterion (two rounds minimum)**: RSI is supported iff `Delta_1 > 0` and
`Delta_2 >= 0.8 * Delta_1`. Otherwise report **SI without RSI** (a single gain that does not recur).

**Target**: final pi_final - Phase A base rate >= **+3.0 pp**, paired, exact McNemar p < 0.05.
Below that the result is an honest null; +2 pp is inside the guard's resolution and cannot be claimed.

### 2.8 Stop / kill criteria (cheapest first)

1. **Strict admission < 1%** over round 1 -> stop, insufficient signal.
2. **Delta_1 < 0** -> stop, design failure (the loop made things worse).
3. **Guard rejects two consecutive updates** -> stop, roll back to the last accepted checkpoint and
   report the loop as not self-sustaining.
Any stop is reported with the same statistics as a completed run.

### 2.9 Cost accounting

Every launcher exports `OMP_NUM_THREADS=6 MKL_NUM_THREADS=6 OPENBLAS_NUM_THREADS=6
NUMEXPR_NUM_THREADS=6`. GPUs 4,5,6,7 only; CUDA_VISIBLE_DEVICES is set per process; every PID is
recorded under `pids/`; no pattern kills.

---

## 3. Reporting rules

* Every rate is paired and carries a CI; Wilson for single rates, paired bootstrap (10,000
  resamples) for differences; exact McNemar for discordant pairs.
* Every arm run is reported, including failures and aborted shards.
* RESULTS.md leads with the verdict: Phase-A base rate, per-round Delta, whether RSI (not just SI) is
  supported, and the final held-out result against the Phase-A baseline.