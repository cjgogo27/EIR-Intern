# VALIDATION.md — Recursive Self-Improvement loop with a noise-aware promotion rule
## LIBERO-Long, seeded at the delivered OFT champion `ckpt/step_25000.pt`

**Written:** 2026-10-25T02:20Z (10:20 +08), before any candidate mutation was evaluated.
**Host:** `r1@203.160.93.78`. **All writes:** `/data2/cjtest_beat/rsi/` only; everything else under
`/data2/cjtest_beat/` is read-only in this phase.
**Status of this document:** pre-registration. It is stamped (`sha256sum` into `logs/stamp.log`)
before round 1 runs and is not edited afterwards; every later change goes into an addendum with its
own stamp.

---

## 0. What is being tested

| | |
|---|---|
| **Seed champion** | `oft/ckpt/step_25000.pt` (sha256 `76d223137d223466f9e92eeb58dcd74fa70c2cbb34f7cf964c081385c4fb61fc`), LoRA r=32 + K=8 continuous-L1 chunk head, the deliverable that scores **382/500 = 76.4 %** on LIBERO-Long |
| **Hypothesis H1 (loop)** | at least one mutation family contains a change that improves the champion by more than the pilot's noise floor |
| **Hypothesis H2 (guardrail)** | the noise-aware rule admits fewer noise promotions than the naive rule, and the naive rule's promotions fail to replicate on the held-out grid |
| **Core methodological claim** | at the pilot sizes an RSI loop can afford on this benchmark (n=60–100 paired episodes), a promotion threshold equal to the exact-McNemar 80 %-power MDE rejects essentially every real mutation — including real improvements — and that is *correct*, because the naive alternative promotes noise at a rate near 100 % |

---

## 1. Grids, and one impossibility that must be declared

`probe0.py` (→ `res/probe0.json`) reads the suite: **10 tasks, `get_task_init_states(t).shape = (50, k)`**
for every task. **LIBERO-Long has exactly 50 initial states per task and index 50 does not exist.**

The brief asks for a pilot on **init states 40–59**, "disjoint from the final evaluation grid". On this
benchmark that is arithmetically impossible: the final protocol is states 0–49, i.e. *all* the states
that exist. The brief's own ceiling statement in `long/RESULTS.md` says the same thing (500 is the
ceiling, not 1,000).

| grid | definition | n | role |
|---|---|---|---|
| **P (pilot)** | tasks 0–9 × states **40–49** | **100** | every candidate is evaluated here, paired, on the same episodes |
| **F (final)** | tasks 0–9 × states **0–49** | **500** | the published protocol; the champion's F score is the archived 382/500 |
| **R (replication)** | tasks 0–9 × states **0–39** = F \ P | **400** | the pilot-free part of F; the honest replication estimate for a promoted candidate |

Consequences, all of which are disclosed rather than papered over:

1. **P ⊂ F.** The pilot cannot be disjoint from the final grid on this benchmark. The substitute is the
   split: P (100) measures selection, R (400) measures replication. A candidate's headline number is
   never R alone — R is a subset of published F and is reported as such.
2. **P is contaminated for the seed.** States 45–49 were the selection grid that chose step 25,000 over
   20,000/30,000 in the previous phase. The champion's P score is therefore **inflated by its own
   selection** (measured: 82/100 on P vs 76.4 % on F). This biases the guardrail *against* candidates —
   the conservative direction for a claim of the form "we did not promote noise".
3. **No independent test set remains on LIBERO-Long.** All 500 published episodes have been consumed by
   this project. Every F measurement in this phase is therefore a second look at published episodes and
   is labelled *confirmatory*, never pre-registered-test. R (n=400) is the cleanest available estimate
   of a candidate's effect because it is disjoint from the grid the candidate was selected on.

---

## 2. Statistics (fixed before the first candidate)

* **Pairing**: episode-for-episode by `(task_id, episode_idx)`; the initial state is the pairing key and
  the per-episode seed is `7*100000 + task*1000 + episode_idx` in both arms. No independent-proportion
  test is used anywhere.
* **Exact McNemar**: two-sided binomial test on the discordant pairs (`scipy.stats.binomtest(b, b+c, 0.5)`).
* **Paired CI**: percentile bootstrap over episodes, 10,000 resamples, seed 12345.
* **Discordance** `p_d = (b + c) / n`, taken **from the first 50 matched episodes** of the pilot
  (tasks 0–4 × states 40–49, the first 50 episodes in the harness's task-major order).
* **Threshold**: `MDE80(n, p_d)` = the smallest paired effect reaching 80 % power under the exact
  two-sided McNemar test at the pilot's n and measured p_d (`code/power_long.py`, bisection, α = 0.05).
  Pre-computed table (`res/power_table.json`):

| n | p_d=0.08 | 0.10 | 0.15 | 0.20 | 0.25 | 0.30 | 0.384 |
|---|---|---|---|---|---|---|---|
| **50** | n/a | n/a | n/a | 17.57 | 19.86 | 21.88 | 24.85 |
| **100** | 7.89 | 8.84 | **11.00** | 12.77 | 14.42 | 15.85 | 17.84 |
| **200** | 5.70 | 6.40 | 7.94 | 9.12 | 10.15 | 11.12 | 12.60 |
| **400** | 4.11 | 4.56 | 5.57 | 6.44 | 7.18 | 7.86 | 8.87 |
| **500** | 3.65 | 4.07 | 4.99 | 5.74 | 6.41 | 7.01 | 7.91 |
| **1000** | 2.58 | 2.87 | 3.51 | 4.04 | 4.51 | 4.93 | 5.57 |

Power to certify a **genuine +5 pp** improvement with a 100-episode pilot: **0.24** at p_d=0.10,
**0.18** at p_d=0.15, **0.14** at p_d=0.20. Power for +8 pp: 0.67 / 0.46 / 0.35. This is the design's
central arithmetic and it is stated before the fact, not after.

---

## 3. The two promotion rules

**Guardrail (the contribution).** A candidate is promoted **iff both**:

```
G1: delta_pp(candidate - champion) > MDE80(100, p_d_first50)
G2: paired 95 % bootstrap CI lower bound > 0
```

`MDE80` is fixed by the pilot's own discordance, so the bar is data-adaptive but computed *before* the
delta is compared against it. Rejection reasons are recorded verbatim per candidate:
`delta <= MDE`, `CI includes 0`, or both.

**Naive control (the baseline the paper argues against).** Promote **iff `delta_pp > 0`**; if several
candidates in a round are positive, take the largest. This is the "improve on the pilot, keep the best"
rule that RSI-style loops use by default.

**Replication definition (pre-registered).** A promotion *replicates* iff on the held-out grid **F** the
candidate's paired delta against the champion is **> 0 with exact McNemar p < 0.05** — the same bar the
champion itself had to clear (`ADDENDUM3` A3.5). Secondary, and reported separately: the delta on **R**
(states 0–39, disjoint from the pilot), and whether the F delta is at least half the pilot delta.
A promotion with a positive but non-significant F delta is reported as **not replicated**, not as a win.

---

## 4. The loop

Round structure: propose N candidates → evaluate every one on P → promote at most one if it clears the
guardrail → the promoted candidate becomes the parent of the next round. If nothing clears, the parent
is unchanged and the round is recorded as a rejection round (this is a legitimate and, on this
benchmark, likely outcome).

| round | family | candidates (all measured against the champion on P) |
|---|---|---|
| **R1** | harness — re-plan interval | `H00_exec1` (power witness, K=1 behaviour) · `H01_exec2` · `H02_exec4` · `H03_exec6` |
| **R2** | harness — wait-steps, centre-crop | `H04_wait0` · `H06_wait20` · `H07_crop100` · `H08_crop95` |
| **R3** | harness — crop/clip/re-anchor/prompt | `H09_crop85` · `H10_clip10` · `H11_reanchor` · `H12_prompt2` |
| **R4** | model — training | `M02_augoff` (augmentation off, low-LR polish) · `M03_headlr` (head LR 3e-3) |
| **R5** | model — training (budget permitting) | `M01_k12` (fresh K=12 head on the champion's LoRA) |

Notes.

* **Chunk size K is both families.** `K ≠ 8` needs a new head, so it cannot be a free harness mutation.
  The cheap form is the *re-plan interval* `--oft_exec_k` (execute m of the 8 predicted actions, then
  re-query) — that is H01–H03 and it is exactly what a K=2/4/6 policy does at test time. The expensive
  form is `M01_k12`, a retrained 12-step head.
* `H00_exec1` is a **power witness, not a promotion candidate**: the delivered K=1 ablation measured
  −28 pp on 100 episodes, so a pilot that cannot see it is broken. It calibrates "the pilot is not
  blind, it is only under-powered for small effects".
* Model mutations are **resume-compatible** by construction: all start from `step_25000.pt`, so the
  parent is the champion and the comparison is a true improvement test rather than a restart.

---

## 5. Stage 3 (held-out confirmation)

Full **F** (500 episodes) is run for: the champion itself (archived 382/500, re-verified on P), the
**top-2 guardrail-rejected candidates**, and **every distinct naive-rule winner** (one per round, ≤ 5).
Each F evaluation yields the paired delta on F, on R (n=400), and on P (n=100, consistency check).

---

## 6. Budget and kill rules

| line | cap |
|---|---|
| GPU-hours, all stages | **≤ 30** (hard) |
| training segment | **≤ 4.0 GPU-h** each; 2 runs planned, a third only if the budget allows |
| pilot per candidate | 100 episodes ≈ **0.3 GPU-h** |
| full F | 500 episodes ≈ **1.3 GPU-h** at the delivered 9.3 s/episode |

Kill / stop rules, all fixed now:

1. **`check_preproc_rsi.py` must pass before the first training step.** It re-runs the four delivered
   assertions (A: flip+resize equals the harness, B: the flip is applied, C: the input builder equals
   `vla_tools.build_inputs` bitwise, D: the fast pixel path equals the processor) **and** assertion E:
   the new parametric builder at its defaults is bitwise equal on both `input_ids` and `pixels`, and the
   mutation knobs are not inert. Result: **PASS** (see `res/check_preproc.json`, run 02:00Z).
2. A training segment aborts on non-finite loss or pre-clip grad norm > 1000 (unchanged from the
   delivered run) and the preceding checkpoint stands.
3. A shard whose record count differs from the grid aborts the candidate's statistics (no partial
   scoring, no silent padding).
4. GPU 1 is never used for the simulator. A card is used only with > 20 GB free and < 25 % utilisation,
   claimed by an `mkdir` lock holding the holder's pid; a card running a training job is never used for
   evaluation.
5. If the GPU-hour cap is reached before Stage 3 completes, the loop stops and the report states which
   stages ran.

---

## 7. Deviations and environment, declared up front

1. **Pilot grid** = states 40–49, not 40–59 (states 50–59 do not exist — §1).
2. **P is not disjoint from F** (§1.1); R = states 0–39 is the reported pilot-free subset.
3. **The harness is a copy** (`code/run_long_ab_rsi.py`), because `oft/` is read-only in this phase. It
   is byte-identical to the delivered `run_long_ab_oft.py` except for the declared mutation flags; the
   patch is machine-checked (`code/make_rsi_code.py`, ~1 replacement per flag, each asserted to match
   exactly once) and diffed to `logs/rsi_code.diff`. Preprocessing identity is assertion C/E above.
4. **Python** is the project environment `/data2/cjtest_beat/envs/libero_v/bin/python` (the environment
   every archived number was produced in), not the mobility environment named in the brief.
5. **Training segments are shorter than the 4 GPU-h cap** (≈2.2 GPU-h) because only one card on this
   host is free of other tenants' training jobs; this is declared before the runs, not after.
6. **Teacher-forced L1 is never used** for selection, scoring, or anything else. Closed-loop only.
7. **Host contention.** Other tenants hold 5–7 of the 8 H200s. Episode *outcomes* are unaffected
   (fixed seeds, deterministic physics); wall-clock and therefore GPU-hour accounting is inflated, and
   the inflated figure is what gets reported.

---

## 8. Files this pre-registration binds

| file | content |
|---|---|
| `res/candidates.json` | the candidate set, with the exact harness/training arguments |
| `code/power_long.py` | the MDE/power implementation (copied unchanged from `long/code`) |
| `code/pair_stats.py` | paired statistics + the two decisions, one JSON per candidate |
| `code/guardrail.py` | the two loops replayed over the round records |
| `res/stats_<id>.json` | per-candidate record: delta, CI, p, p_d, MDE, promote/reject + reason |
| `logs/stamp.log` | timestamp + sha256 of every document and code file at launch |
