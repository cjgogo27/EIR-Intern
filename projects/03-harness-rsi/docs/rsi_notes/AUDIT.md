# AUDIT — Agent OFT vs Agent MULTI, LIBERO-Long

**Auditor:** independent (read-only on `/data2/cjtest_beat/`).
**Snapshot window:** 2026-10-24 09:51–10:02 UTC (17:51–18:02 +08), host `r1@203.160.93.78`.
**Target:** beat OpenVLA-Long paper 53.7 pp; reproduced comparator 258/500 = 51.60 pp.
**Scope caveat:** neither brief exists as a file on disk. Both agent directories were created at **09:52 UTC**, one minute after this audit began. The quotations below are from the launch description given to me; the filesystem evidence is timestamped. This is a live snapshot, not a post-mortem: no training had been launched by either agent as of 10:02 UTC.

---

## Summary

| # | Finding | Severity |
|---|---|---|
| F1 | No exclusive GPU exists; both agents intend to train on the same host and have no claim/lock mechanism | **BLOCKER** |
| F2 | The local "OFT reference" is 2 eval files + docs; it cannot even import against `repos/openvla`, and there is no training code | **BLOCKER** |
| F3 | The official OFT schedule is 150,005 steps at batch 8 × 8 GPUs (~9.6 M samples, ~133 GPU-h); the stated 8 GPU-h training budget is ~6 % of it | **BLOCKER** |
| F4 | The OFT implementation being written is not the OFT recipe: 1 image, no proprio, width-2048 head, no 150k schedule | **MAJOR** |
| F5 | MULTI is downloading only 3 of the 4 suites (1,500 demos, not ~2,000); `libero_spatial` is never referenced | **MAJOR** |
| F6 | At snapshot, neither dataset is loadable: all 10 OFT files are truncated, MULTI has 2/8 object files, 0 goal/Long | **MAJOR** |
| F7 | The 258/500 baseline is exactly reconstructable and pair-able, but only through `run_long_ab.py` with the same episode keys | **MAJOR** |
| F8 | OFT cannot be evaluated by `run_long_ab.py` as-is; its checkpoint format and action path are outside the harness | **BLOCKER** |
| F9 | 25-episode checkpoint selection has a 10 pp standard error and a ~38–43 pp McNemar MDE: it cannot see an 8.5 pp effect | **MAJOR** |
| F10 | Selecting the best of 5 checkpoints on 25 episodes inflates the apparent score by ~11.5 pp — larger than the target effect | **MAJOR** |
| F11 | "5 tasks × 5 episodes" is ambiguous and composition-biased: a 5-task subset can differ from the suite by +11.6 pp by task choice alone | **MAJOR** |
| F12 | The 6 GPU-h eval budget is arithmetically impossible: the 500-episode final eval alone is 11.26 GPU-h | **MAJOR** |
| F13 | Total 8+6 GPU-h budget is exceeded by 1.8–5.0 GPU-h even at 20–30k training steps; at the official 150k it is exceeded by ~16× | **MAJOR** |
| F14 | Training/eval preprocessing mismatch: eval rotates 180° and center-crops 90 %; the OFT data prep stores raw, unrotated 128×128 frames | **MAJOR** |
| F15 | Loader stack: `h5py` is present, but `dlimp`, `tfds`, `peft`, `flash_attn` are absent; the official pipeline cannot run | **MINOR** (custom loader is viable) |
| F16 | MULTI's initialization is unspecified and the base `openvla/openvla-7b` is not on disk; only two 15 GB fine-tuned checkpoints exist | **MAJOR** |
| F17 | No pre-registration, no written brief, no numeric kill rules in either directory | **MAJOR** |
| F18 | Brief is internally inconsistent on architecture and cost: continuous head vs token head, but "same selection and eval protocol" | **MINOR** |
| F19 | Selection states overlap the final 500 (same first-50 states), so the final estimate is mildly contaminated; the benchmark has 100 states/task | **MINOR** |
| F20 | Disk is 94 % full (229 GB free); downloads plus pre-resized caches are ~50–90 GB | **MINOR** |

---

## A. Prerequisites and data

### F1. [BLOCKER] No exclusive GPU exists; two training agents on one host with no claim mechanism

Evidence, `nvidia-smi` at 09:51 and 10:00 UTC:

| GPU | 09:51 used / util | 10:00 used / util | owner at snapshot |
|---|---|---|---|
| 0 | 43,698 MiB / 0 % | 78,469 MiB / 67 % | root PID 3927196 (33 d) + `cjtest_beat2` PIDs 202775/202776 |
| 1 | 1 MiB / 0 % | 16,106 MiB / 100 % | Long eval shard, then a 102 GB allocation at 10:01 |
| 2 | 50,866 MiB / 0 % | 50,866 MiB / 0 % | root PID 3875249 (33 d) |
| 3 | 90,143 MiB / 0 % | 90,143 MiB / 85 % | root PIDs 3868229 + 2752609 |
| 4–7 | 16–50 GB / 40–69 % | 17–48 GB / 37–67 % | four `run_long_ab.py` PIDs 184623, 200634, 203904, 206234 |

At 10:00 UTC **all eight H200s had a compute allocation**; at 10:01 GPU 1 jumped to 102,148 MiB / 100 %. No directory contains a lock, pid, or card-claim file (`find … -iname '*lock*' -o -iname '*claim*'` returned nothing). Both agents' briefs say they intend to train; if both pick the most-free card they will contend, and there is no convention that says who owns it.

Memory is not the limiting factor (a 45.7 GB LoRA job fits on GPUs 0/1/2 and marginally on GPU 3 with 53.6 GB free), but **there is no exclusive card**, and GPU 3 is within 8 GB of a 45.7 GB peak.

The prior Long experiment is still running: at 10:00 UTC vote was 206/250 and reanchor 199/250 (≈2 episodes/min each), so GPUs 4–7 free at ≈10:25–10:40. Its `finish.sh` then launches `bench_cost_long.py` on the first GPU with `memory.used < 123000 MiB && util < 20 %`, which at that moment is likely GPU 2 — a card already holding 50.9 GB from another tenant. The heuristic treats "0 % util" as "free".

**Smallest fix:** stop launching anything until the Long experiment's `finish.log` says `ALL_DONE` and `nvidia-smi` shows a card with no compute app; then assign one card per agent with `CUDA_VISIBLE_DEVICES` and a lock file containing pid, card, and start time. Do not run both on the same card.

### F2. [BLOCKER] The local OFT reference is not an implementation; it is two eval scripts and documentation that cannot import against the local repo

`/home/r1/piper_benchmark_campaign_20261024_v1/lane_c/openvla_oft_reference/` contains exactly:

```
source_manifest.json   (pins github.com/moojink/openvla-oft commit e4287e9)
LIBERO.md  SETUP.md  LICENSE
experiments/robot/libero/run_libero_eval.py
experiments/robot/openvla_utils.py
```

There is **no** `vla-scripts/finetune.py`, **no** `prismatic/models/action_heads.py`, **no** `prismatic/models/film_vit_wrapper.py`, **no** `prismatic/vla/constants.py`. The two eval files import all of those:

```
from experiments.robot.openvla_utils import (get_action_head, get_proprio_projector, ...)
from prismatic.models.action_heads import DiffusionActionHead, L1RegressionActionHead
from prismatic.models.film_vit_wrapper import FiLMedPrismaticVisionBackbone
from prismatic.vla.constants import NUM_ACTIONS_CHUNK
```

and the local `repos/openvla/prismatic` tree has none of them:

```
ls /data2/cjtest_beat/repos/openvla/prismatic/models/action_heads.py   -> No such file
ls /data2/cjtest_beat/repos/openvla/prismatic/models/film_vit_wrapper.py -> No such file
grep NUM_ACTIONS_CHUNK /data2/cjtest_beat/repos/openvla/prismatic/vla/constants.py -> No such file
```

So the reference eval code is **not runnable** against the installed `openvla` package. The agent is writing OFT from scratch: `oft/code/oft_lib.py` (13,901 B, 09:57) implements `LoRALinear`, `ChunkHead`, `OFTPolicy`, checkpoint I/O; `oft/code/prep_data.py` (3,089 B, 09:57) reads the HDF5. There was no training loop as of 10:02.

What is reusable from prior agents:

* `agentD/head_lib.py` — `ChunkHead: Linear(4096,1024) → GELU → Linear(1024, 8*7)`; `agentD/chunk_policy.py`; `agentD/run_eval_chunk.py` (chunk queue + eval harness); `agentD/features.py` (HDF5 → frozen features).
* `agentE/prep_data.py` — working HDF5 → 224×224 cache with the **180° flip** and no-op filtering; `agentE/train_lora.py` — custom LoRA trainer that actually ran (0.410 s/step, 45.7 GB); `agentE/merge_adapter.py`.
* `agentA/parallel_decode.py` — token-level block decoding, 1.27–1.38×; orthogonal to OFT's continuous head. **Not** reusable as an OFT head.

What is not reusable: any trained continuous head. `agentD`'s head was trained on **frozen** features and failed hard: D1 (k=1, no chunking) **133/250 = 53.2 %** vs its paired baseline **205/250 = 82.0 %** (McNemar p = 4.8e-13). Its weights are worse than useless; only the class and loader are reusable.

**Smallest fix:** either (a) clone the pinned OFT commit and build a separate environment (torch 2.2, custom transformers fork, `dlimp`, `tfds`, `peft`, `flash-attn`), which is a multi-hour to multi-day task, or (b) explicitly re-scope the route as "a simplified continuous-head variant inspired by OFT", not "the OFT recipe", and pre-register that deviation.

### F3. [BLOCKER] The official OFT schedule is 150,005 steps at batch 8 on 8 GPUs; 8 GPU-h is ~6 % of the reference compute

From the local `openvla_oft_reference/LIBERO.md`, the paper's own LIBERO command is:

```
--max_steps 150005  --batch_size 8  --num_images_in_input 2  --use_proprio True
--use_l1_regression True  --use_film False  --lora_rank 32
... "should reproduce our OpenVLA-OFT results if X = 8 and the 150K step checkpoint is evaluated."
```

Compute:

* 150,005 steps × batch 8 × 8 GPUs = **9.6 M samples**.
* At the measured 0.410 s/step (`agentE/RESULTS.md:70`, batch 16, 1 image, seq 294, 45.7 GB), a 2-image OFT step is ≈0.45–0.55 s: **150k steps ≈ 18.75–22.9 h wall on one GPU**, i.e. **150–183 GPU-h** on 8 GPUs. Even at `agentA`'s lower bound of 0.344 s/step (LM-head-only training, no data loading) it is **14.3 h wall / 115 GPU-h**.
* The brief's 8 GPU-h training budget is therefore **6 %** of the reference compute.

At the planned 20–30k steps:

* 30k × batch 8 = 0.24 M samples = **2.5 %** of the official sample budget.
* 30k × batch 16 = 0.48 M = **5 %**.
* 30k steps × 0.45–0.55 s = **3.75–4.6 GPU-h** — it fits 8 GPU-h, but it is not the recipe.

**Smallest fix:** decide explicitly which claim is being made. If it is "OFT reproduction", allocate ~130–180 GPU-h (not 8) or stop. If it is "a cheap continuous-head probe", rename it, pre-register the 30k-step limit, and judge it against 51.6 %, not against the OFT paper.

---

## B. OFT recipe feasibility

### F4. [MAJOR] The code being written is not the OFT recipe: one image, no proprio, 2048-wide head, no empty-token readout, no 150k schedule

`oft/code/prep_data.py` reads only:

```
im = np.asarray(g["obs/agentview_rgb"][:], dtype=np.uint8)
```

The HDF5 also contains `eye_in_hand_rgb (T,128,128,3)`, `ee_states (T,6)`, `gripper_states (T,2)` — verified on the first complete Object file: `obs agentview_rgb (169,128,128,3)`, `eye_in_hand_rgb (169,128,128,3)`, `ee_states (169,6)`, `gripper_states (169,2)`, `joint_states (169,7)`, `actions (169,7)`. The official OFT command uses **2 images** and **proprio**; the new code uses neither.

`oft/code/oft_lib.py`:

* `ChunkHead(hidden=4096, width=2048)` — the official `L1RegressionActionHead` is `Linear(4096,4096) → GELU → Linear(4096,4096) → GELU → Linear(4096, 7*8)`.
* `predict_chunk` / `forward_train` use `out.hidden_states[-1][:, -1, :]` — the original prompt's final token, not the OFT empty-token readout.
* No `NUM_ACTIONS_CHUNK`/`PROPRIO_DIM` constants, no proprio projector, no FiLM.
* `inject_lora` uses `alpha=32` (scaling 1.0); the original OpenVLA finetune uses `lora_alpha=min(rank,16)` (`repos/openvla/vla-scripts/finetune.py:176`), i.e. scaling 0.5 for r=32.

None of this is necessarily fatal, but the route cannot be described as "the OpenVLA-OFT recipe". It is a from-scratch continuous-L1 + chunking variant on one camera, with a randomly initialized head.

**Smallest fix:** either add `eye_in_hand_rgb` and the 8-D proprio (and match the official head/readout), or explicitly pre-register the simplified variant and stop citing OFT's published numbers as the prior.

### F5. [MAJOR] MULTI is downloading 3 of 4 suites, not "all four (~2000 demos)"

`multisuite/code/make_dl_list.py` loops over:

```python
for suite in ["libero_object", "libero_goal", "libero_10"]:
```

`_dl_list.txt` has exactly 30 unique lines: 10 Object + 10 Goal + 10 Long. `_manifest_sizes.json` has 30 entries. `grep -rn spatial /data2/cjtest_beat/multisuite` matches only the unused `probe_hf.py` list. `libero_spatial` is **never** referenced by the downloader or any code. The 500 Spatial demos do exist at `/data2/cjtest_beat/agentD/data/libero_spatial` (5.9 GB, 500 demos, 62,250 timesteps, per `agentD/RESULTS.md`), but nothing in `multisuite/` points there.

At 50 demos/task × 10 tasks/suite, the download is 1,500 demos; the brief says ~2,000. The whole premise ("co-train on all four suites") is not being executed.

**Smallest fix:** add the 10 Spatial files to the list (they are already on disk) or relabel the experiment as 3-suite co-training. Do this before the first training step, not after.

### F6. [MAJOR] At snapshot, neither dataset is loadable

At 09:59 UTC:

```
oft_libero_10    files=10 openable=0 bad=10 demos=0 steps=0 size=6.83GB
multi_object     files= 8 openable=2 bad= 6 demos=100 steps=16038 size=3.50GB
multi_goal       files= 0 openable=0 bad= 0
multi_libero_10  files= 0 openable=0 bad= 0
```

Every OFT `libero_10` file raises:

```
OSError: Unable to synchronously open file (truncated file: eof = 286334976,
sblock->base_addr = 0, stored_eof = 1319613988)
```

i.e. the download was still in progress when the agent began writing the pipeline. `oft/data/prepped/` does not exist yet. MULTI has `verify_dl.py`, but it compares file **sizes only**; OFT has no verifier at all. Downloads are from `yifengzhu-hf/LIBERO-datasets`, not the RLDS `openvla/modified_libero_rlds` the official pipeline expects.

**Smallest fix:** after download, run an `h5py` open + demo count + total-frame check on all files, and a size/sha check against the HF metadata; do not start `prep_data.py` until every file opens. The expected counts are 50 demos/file and 10 files/suite.

---

## C. Resource conflict

### F7. [MAJOR] The 258/500 baseline is exactly reconstructable and pair-able, but only through `run_long_ab.py` with the same episode keys

The baseline is on disk as four per-episode JSONL shards:

```
/data2/cjtest_beat/long/logs/diag_base_full__t0-3__gpu4.jsonl
...__t3-6__gpu5.jsonl  ...__t6-8__gpu6.jsonl  ...__t8-10__gpu7.jsonl
```

Reconstruction (venv Python, `json` only):

```
files 4  records 500  dups 0
successes 258  rate 51.6
missing keys 0
```

Each record has `task_id`, `episode_idx`, `success`, plus `n_env_steps`/`wall_s`. `run_long_ab.py` writes exactly those keys at line 278 and line 406. `final_report.py:3` states: "Reads the per-episode diag JSONLs, pairs by (task_id, episode_idx)". The episode loop is:

```python
for task_id in range(cfg.task_start, _task_end):
    initial_states = task_suite.get_task_init_states(task_id)
    for episode_idx in range(cfg.ab_ep_start, cfg.num_trials_per_task):
        set_seed_everywhere(cfg.seed*100000 + task_id*1000 + episode_idx)
        obs = env.set_init_state(initial_states[episode_idx])
```

So **exact pairing is available** if the new model is evaluated by this same file with `--task_suite_name libero_10 --center_crop True --num_trials_per_task 50 --ab_ep_start 0 --task_start 0 --task_end 10 --seed 7`.

The catch is F8.

**Smallest fix:** freeze the command line in writing and add a pre-eval assertion that the new run produced exactly the 500 baseline `(task_id, episode_idx)` keys; refuse to score otherwise.

### F8. [BLOCKER] OFT cannot be evaluated by the paired harness as-is; its checkpoint is outside the harness

`run_long_ab.py` imports `get_model` / `get_vla_action` and decodes **action tokens**:

```python
from experiments.robot.robot_utils import get_model, ...
import vla_tools as VT
...
inputs = VT.build_inputs(processor, img, task_description, center_crop=cfg.center_crop)
d = VT.decode(model, inputs, cfg.unnorm_key, ...)
action = VT.action_from_tokens(...)
```

There is no `action_head`, `proprio`, or chunk-queue path. The OFT checkpoint is a custom payload `{lora: {...}, head: {...}}` (`oft_lib.save_ckpt`), not a Hugging Face `OpenVLAForActionPrediction` directory. So OFT must either:

1. add an `--ab_policy oft` branch to `run_long_ab.py` that replaces **only** the action call and leaves the env loop, initial-state loading, `max_steps=520`, and diag writer byte-identical; or
2. write a separate eval. Then it must reproduce the same per-episode log keys and the same 500 initial states, or the pair is void.

The reference OFT `run_libero_eval.py` logs a different format (per-episode success line, no `diag` JSONL), uses `num_open_loop_steps=8`, and requires `action_head`/`proprio_projector`; it cannot be used unchanged with `run_long_ab.py`'s comparator.

**Smallest fix:** add the `--ab_policy oft` branch to the existing harness and prove it by first evaluating the **unmodified** `ckpt/openvla-7b-finetuned-libero-10` through that branch on 25 episodes; it must reproduce the baseline's 25-episode prefix (within noise) before any OFT checkpoint is scored.

### F9. [MAJOR] 25-episode checkpoint selection has ~10 pp SE and a ~38–43 pp McNemar MDE

At the baseline rate 51.6 %:

| n | binomial SE | 95 % CI half-width |
|---|---|---|
| 25 | **9.99 pp** | **±19.6 pp** |
| 50 | 7.07 pp | ±13.9 pp |
| 100 | 5.00 pp | ±9.8 pp |
| 250 | 3.16 pp | ±6.2 pp |
| 500 | 2.23 pp | ±4.4 pp |

A 25-episode estimate cannot distinguish a 51.6 % checkpoint from a 71 % one. The exact paired McNemar MDE at the measured discordance `p_d = 0.44` is ~**42.7 pp** at n=25, ~29.9 pp at n=50, ~20.9 pp at n=100, ~8.5 pp at n=500 (the project's own `long/logs/mde_report.txt` gives 8.47 pp at n=500). The prior run's own `stats_base500.json` reports a 25-episode-per-task MDE of **38.4 pp**.

The brief's "5 tasks × 5 episodes" selection is therefore an estimator with a ±19.6 pp 95 % interval. It can detect a collapse to ~20 %; it cannot rank a 55 % checkpoint against a 60 % checkpoint, which is exactly the decision it is being used for.

**Smallest fix:** select on ≥250 paired episodes (MDE ~13 pp) or drop success-based selection entirely and use held-out L1 loss plus a fixed final checkpoint. If selection must stay cheap, use it only as a **kill** gate (e.g. "stop if <45 %"), never as a promotion gate.

### F10. [MAJOR] Winner's curse: selecting the best of 5 checkpoints on 25 episodes adds ~11.5 pp of fake score

Monte Carlo, 5 checkpoints all truly at 51.6 %, each evaluated on 25 episodes:

```
E[max observed] = 63.1 %   (true 51.6 %, optimism +11.5 pp)
P(a 51.6 % checkpoint shows >= 60 %) = 0.262
P(a 51.6 % checkpoint shows >= 68 %) = 0.074
```

Even with 4 checkpoints the optimism is +10.2 pp; with 6 it is +12.5 pp. That is **larger than the 8.5 pp target**. The selection curve will therefore show an apparent "best checkpoint" around 63 % that is statistically indistinguishable from the 51.6 % baseline, and the final 500-episode eval will regress toward 51.6 %. If the checkpoints are correlated (same run at 5k, 10k, …), the optimism is reduced, but the 10 pp per-checkpoint SE does not go away.

**Smallest fix:** do not take a max over 25-episode estimates. If a selection curve is required, pre-register a promotion rule that includes a significance test against baseline on the same episodes (e.g. McNemar p < 0.10 **and** ≥60 %), and report the selected checkpoint's final score as the only unbiased number.

### F11. [MAJOR] "5 tasks × 5 episodes" is ambiguous and composition-biased

The brief does not say **which** five tasks, whether it means 25 total or 25 per task, or whether the states are the first 50 (the final-eval states). The baseline's per-task rates span 30 %–74 %:

```
task 8 = 15/50 = 30 %      task 5 = 37/50 = 74 %
task 4 = 16/50 = 32 %      task 1 = 35/50 = 70 %
```

A five-task subset such as tasks {1,5,7,0,2} averages (70+74+60+56+56)/5 = **63.2 %**, i.e. **+11.6 pp** over the 51.6 % suite mean **by task choice alone**. With 5 episodes/task, the task composition dominates the estimate.

**Smallest fix:** fix the task list in writing; preferably use all 10 tasks and 5 episodes each (n=50, SE 6.8 pp) and state that the estimate is not comparable to the 10-task final.

### F12. [MAJOR] The 6 GPU-h eval budget is arithmetically impossible

From `long/logs/final_report.json` and `long/RESULTS.md` §1:

```
base: n=500, gpu_h=11.264578754968113, wall_mean_s=81.10496703577041,
      wall_median_s=87.74956917762756, steps_mean=408.716, s_per_step=0.1960
wall clock: 2 h 46 m on 4 shards (05:25:47 -> 08:12 UTC)
```

* 500 episodes × 81.1 s = **11.26 GPU-h**.
* 4–6 validations × 25 episodes × 81.1 s = **2.25–3.38 GPU-h**.
* Eval total = **13.5–14.6 GPU-h** versus a 6 GPU-h eval budget.

The 500-episode final alone is **1.9×** the entire eval budget. Sharding across 4 GPUs changes wall clock (≈2.8 h) but not GPU-hours.

**Smallest fix:** either budget 11.3 GPU-h for the final and reuse the 258/500 baseline (do not re-evaluate the comparator), or cut the final to n=100–150 and accept the correspondingly larger MDE; do not quote 6 GPU-h for a 500-episode paired eval.

### F13. [MAJOR] Total budget is exceeded even at 20–30k training steps; at 150k it is exceeded by ~16×

Using measured costs:

| line item | MULTI (1 image) | OFT (2 images, est.) |
|---|---|---|
| 20k steps | 2.28 GPU-h | 2.5–3.1 GPU-h |
| 30k steps | 3.42 GPU-h | 3.75–4.6 GPU-h |
| 4–6 validations (25 ep) | 2.25–3.38 GPU-h | 2.25–3.38 GPU-h |
| final 500 paired | 11.26 GPU-h | 11.26 GPU-h |
| **total** | **15.8–18.1 GPU-h** | **16.3–19.2 GPU-h** |
| **budget** | **14 GPU-h** | **14 GPU-h** |

At the official 150k steps, training alone is 17–23 GPU-h, and the 8-GPU reference is ~133 GPU-h.

**Smallest fix:** stop quoting 8+6 as a sufficient budget. Either reduce the final to n=100 (2.25 GPU-h) and validations to 2 (1.1 GPU-h), or allocate ~20 GPU-h per route and run them sequentially, not in parallel.

---

## D. Data-loading correctness

### F14. [MAJOR] Training/eval preprocessing mismatch: eval rotates 180° and center-crops 90 %; OFT's data prep stores raw, unrotated frames

The eval path is explicit:

```python
# repos/openvla/experiments/robot/libero/libero_utils.py:55-57
img = obs["agentview_image"]
img = img[::-1, ::-1]  # IMPORTANT: rotate 180 degrees to match train preprocessing
img = resize_image(img, resize_size)   # 224
```

and then `get_vla_action` applies `crop_and_resize(image, 0.9, 1)` (`openvla_utils.py:135`) when `center_crop=True`. The HDF5 stores the raw, upside-down 128×128 frames. `oft/code/prep_data.py` writes them as-is:

```python
im = np.asarray(g["obs/agentview_rgb"][:], dtype=np.uint8)
...
np.savez(..., imgs=imgs, acts=acts, ...)
```

There is no `[::-1, ::-1]`, no 90 % random crop, and no 224 resize in `prep_data.py`; the training loop does not exist yet. `agentE/prep_data.py` does apply the flip (`img[::-1, ::-1]`) and calls it out in its docstring — proof that the flip is required. If the OFT training loop consumes `prep_data.py`'s images directly, **the policy trains on upside-down images and is evaluated on upright ones**. That is a silent, catastrophic mismatch.

The same applies to scale: eval resizes the 128×128 frame to 224 and then center-crops 90 % (effective 201.6 px upsampled); training on a plain 128→224 resize without the 90 % crop changes the apparent object scale.

**Smallest fix:** implement the training transform as exactly `rot180 → resize 224 → random crop 90 % → resize 224` (or the documented OpenVLA RLDS transform), and add a unit test that renders one HDF5 frame through both the training and eval transforms and asserts identical output for the center-crop case.

### F15. [MINOR] Loader stack: `h5py` present; `dlimp`, `tfds`, `peft`, `flash_attn` absent

Venv `/data2/cjtest_beat/envs/libero_v` (Python 3.9):

```
h5py OK 3.14.0        transformers OK 4.40.1        torch OK 2.8.0+cu128
tensorflow_datasets MISSING   dlimp MISSING   flash_attn MISSING   peft MISSING
prismatic.models.action_heads -> ModuleNotFoundError: No module named 'dlimp'
```

The official OFT/OpenVLA training scripts use RLDS (`dlimp` + `tfds`) and `peft`; none of that exists. The custom `h5py` route (agentD/agentE) is viable and avoids those dependencies, but then the agent owns the normalization, no-op filtering, chunk-target alignment, and collator.

`oft/code/prep_data.py` does **not** filter no-op frames. The official `libero_10_no_noops` dataset drops `action[:6]==0 & gripper==-1`; `agentE/prep_data.py` implements that filter. Training on no-ops teaches the policy to stand still.

**Smallest fix:** use `agentE/prep_data.py`'s filter and flip as the reference; document the deviation from `*_no_noops` if you choose not to filter.

### F16. [MAJOR] MULTI's initialization is unspecified, and the base checkpoint is not on disk

`ckpt/` contains only:

```
/data2/cjtest_beat/ckpt/openvla-7b-finetuned-libero-10      15G
/data2/cjtest_beat/ckpt/openvla-7b-finetuned-libero-spatial 15G
```

There is no `openvla/openvla-7b` base model; `hf/hub` is 7 MB. The official finetune default is `max_steps=200_000` (`repos/openvla/vla-scripts/finetune.py:88`), and the released Long checkpoint is already LoRA-fine-tuned to 51.6 %. Two very different experiments are possible:

* **Start from base `openvla/openvla-7b`**: needs a ~15 GB download and 20–30k steps is 10–15 % of the 200k default; it may not reach 51.6 %, let alone beat it.
* **Start from the Long checkpoint**: no download, but co-training on 1,500–2,000 demos risks catastrophic forgetting of Long; the brief does not specify a replay ratio or LR.

**Smallest fix:** state the initialization in writing before the first step. If Long-init, keep a Long-only replay fraction and evaluate forgetting on the held-out Long states; if base-init, put the 15 GB download on the critical path and budget more steps.

---

## E. Brief defects

### F17. [MAJOR] No pre-registration, no written brief, no numeric kill rules

At 10:02 UTC neither `oft/` nor `multisuite/` contains a `VALIDATION.md`, `BRIEF.md`, or any plan file. The prior agents did: `agentD/VALIDATION.md` has a sha256 and a written gate set; `agentE` has `VALIDATION.md` with numeric gates. Without a written, hashed pre-registration:

* "select by closed-loop success every 5k steps" has no promotion rule, tie-break, or minimum delta;
* there is no checkable kill rule (what score, at what step, stops the run?);
* the goal can be moved after seeing the curve.

**Smallest fix:** write `VALIDATION.md` with numeric gates (see F9/F10), hash it, and do not edit it after the first rollout.

### F18. [MINOR] The brief is internally inconsistent on architecture and cost

It says OFT uses "continuous L1 action head + action chunking K=8 + LoRA r=32", MULTI "keep[s] OpenVLA's original architecture" (the 256-bin action-token head), and both use "same checkpoint-selection and final-eval protocol". The protocols can be the same, but the two routes are not comparable in compute: `agentD` measured 33.2 ms per decision for a frozen forward + chunk head vs 152.2 ms for the stock 7-token decode (4.58×; at k=8 the per-env-step policy cost falls 36.7×). "Same protocol" therefore does not mean "same cost", and the OFT route's validation is much cheaper per episode. The brief should say whether the comparison is architecture vs architecture or compute-matched.

### F19. [MINOR] Selection states overlap the final 500; the benchmark has 100 states/task, so there is a clean held-out split

`long/RESULTS.md` §0.1: `libero_10` ships **100 initial states per task**; the published protocol reads the first 50. If the "5 tasks × 5 episodes" selection uses episodes 0–4 (or 0–49), those states are also in the final 500, so the checkpoint is selected partly on its own test set. The effect on the 500-episode number is small (25/500 = 5 % contamination, ~0.6 pp), but it is avoidable.

**Smallest fix:** select on states 50–99 (never in the final 500) and leave 0–49 for the paired final.

---

## F. Timeline realism

### F20. [MINOR] Host capacity is fine; disk is 94 % full

* 192 cores, load average 16.4–19.7 at 09:51 — not saturated.
* 2,015 GB RAM, 62 GB used, 1,941 GB available — fine.
* `/data2`: 3.5 T, 3.2 T used, **229–249 GB free (94 % used)**.
* Downloads: OFT Long ~13 GB; MULTI 3 suites ~21 GB. Pre-resized caches: `agentE`'s 62k Spatial frames at 224×224×3 = 9.4 GB; a 2,000-demo four-suite cache at ~180 frames/demo is ~54 GB. Total ~90 GB, which fits, but leaves ~140 GB on a shared 94 %-full volume.

The real timeline constraint is GPU availability (F1), not CPU/RAM/disk.

---

## Verdict

**Neither agent should proceed as currently scoped; MULTI should be stopped, and OFT should be paused and re-scoped rather than launched.** The single hard blocker is F1: all eight H200s carry someone else's allocation, the only card that looked free (GPU 1) was at 102 GB / 100 % by 10:01, and neither agent has a lock or a claim. The second hard blocker is F2/F3: the local "OFT reference" is documentation plus two eval files that do not import against `repos/openvla`, there is no training implementation, and the official recipe is 150k steps × 8 GPUs (~133 GPU-h) against an 8 GPU-h training budget — a from-scratch reimplementation at 20–30k steps is 2.5–5 % of the reference sample budget. The third is F8: OFT's custom checkpoint cannot be scored by `run_long_ab.py` without a new branch, and if it is scored by a different harness the 258/500 pairing — the only thing that gives this experiment 8.5 pp of resolution — is void. Before either agent spends a GPU-hour, four things must be verified: (1) all dataset files open and counts match 50 demos × 10 tasks per suite, with the 180° flip and 90 % crop in the training transform; (2) the paired harness reproduces the baseline's 25-episode prefix through the exact code path that will evaluate the new checkpoint; (3) a card is held with an explicit pid/card lock and the Long experiment's `ALL_DONE` has fired; (4) a hashed pre-registration exists with a numeric kill rule and a selection rule that is not a max over 25-episode estimates. MULTI fails the plausibility test on mechanism and on data (3 of 4 suites, no base checkpoint); it should be stopped or kept only as a control after OFT. OFT is the only route with a mechanism capable of a large effect, but at the current scope it is a multi-day build disguised as an 8-hour run.

## Plain answer: can either route plausibly reach +8.5 pp in the available budget?

**OFT: in principle yes, as scoped no — ~10–20 %.** The mechanism is the only one with a documented large effect: the local OFT reference reports a 97.1 % average across the four LIBERO suites, and even a heavily degraded reproduction would sit far above the 60.1 % bar. But the implementation on disk is a one-camera, no-proprio, 2048-wide-head variant trained for at most 20–30k steps, which is 2.5–5 % of the official 9.6 M-sample schedule, in an environment missing the official stack, with the 180° flip and the paired eval not yet solved. The published result is not evidence about this variant. If the agent were given the full 150k-step recipe on 8 GPUs (~133 GPU-h, 17–23 h wall) I would put the probability at 60–75 %; at 8 GPU-h and 30k steps, 10–20 %.

**MULTI: no — ~3–7 %.** There is no published evidence that co-training the original token-head OpenVLA on four suites moves LIBERO-Long by +8.5 pp. The original paper tuned each suite separately (Long 53.7); the OFT paper's combined-suite 96.8 % uses a different architecture (continuous head, chunking, proprio), not the token head. Co-training 1,500–2,000 demos for 20–30k steps either starts from base (and is likely undertrained relative to the 51.6 % comparator) or starts from the Long checkpoint (and risks forgetting Long). The expected effect is ±2–3 pp, not +8.5.

**Joint:** ~15–25 % that either route clears 60.1 pp within 14 GPU-h, and most of that mass is OFT. The more useful reframing is that the 8.5 pp MDE is the wrong planning number for this decision: a genuine OFT-style improvement is ~40 pp, which a 50–100 episode pilot can see (MDE ~21–30 pp) for 2.3–4.5 GPU-h. Spending 11.26 GPU-h on a 500-episode final before a 50–100 episode pilot has shown a large effect is the budget error that makes the current plan infeasible.
