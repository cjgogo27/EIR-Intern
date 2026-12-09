# RESULTS.md — LIBERO-Long: an effect that can be measured

**Verdict.** **No beat — and this time the negative is resolved rather than merely unresolved.**
OpenVLA on LIBERO-Long reproduces at **51.60 %** (258/500, Wilson 95 % CI [47.22, 55.95]), **−2.10 pp**
from the paper's 53.7 and inside the pre-registered ±3 pp band, using one harness for every arm and for
the comparator. Neither pre-registered intervention beats it: consensus voting (K=4, τ=1.0, batched)
moves the paired success rate by **+0.80 pp** (49 discordant wins vs 47 losses, exact McNemar
p = 0.919, paired bootstrap 95 % CI [−6.80, +8.40]) at a measured **1.134x** decode cost, and
progress-gated re-anchoring moves it by **−0.80 pp** (6 vs 8, p = 0.791, CI [−3.60, +2.00]) at 1.0x
decode cost. Neither arm's point estimate clears 53.7, neither CI excludes 0, and the per-task
directions disagree (voting gains 8 pp or more on four tasks and loses 16-20 pp on two; re-anchoring is
0.0 pp on seven of ten tasks).
**The finding that matters more than either arm:** LIBERO-Long does **not** resolve small effects
either. Its measured paired discordance for voting is **0.384** — 2.4x Spatial's — because its baseline
sits near 50 % instead of 84 %, so the 80 %-power MDE is **11.25 pp at n=250, 8.47 pp at the published
n=500, and 5.96 pp at the benchmark's hard ceiling of 1000**. Long's 46 points of headroom buy the
ability to detect a **large** effect; they do not buy resolution of a 2–3 pp one. That is the answer to
the question the pivot was actually asking, and it is a property of the benchmark, not of the arms.

Target: **OpenVLA-7B (LoRA fine-tune) on LIBERO-Long**, paper **53.7 ± 1.3 %** (CoRL'24,
arXiv:2406.09246). Host `r1@203.160.93.78`, all writes under `/data2/cjtest_beat/long/`. Every number
below comes from `code/final_report.py` (`logs/final_report.json`) or another script in `code/`; none is
typed by hand from a grep. Pre-registrations: `VALIDATION.md` (protocol, power, shared rules),
`VALIDATION_VOTE.md` (arm A), `VALIDATION_REANCHOR.md` (arm B), `VALIDATION_GVOTE.md` (a third arm that
was withdrawn before it ran). Timestamps and sha256 in `logs/launch.log`.

---

## 1. Task 1 — reproduce the Long baseline: **DONE, K1 PASSED**

Protocol: 10 tasks × 50 rollouts, seed 7, `center_crop True`, `num_steps_wait 10`, `max_steps 520`,
7-DoF delta EEF + gripper, greedy decode, `--ab_arm base` in `code/run_long_ab.py`, sharded by task
range over GPUs 4/5/6/7.

| | value |
|---|---|
| episodes | **500 / 500** — 10 tasks × 50, no gaps, 0 duplicate `(task, episode)` keys |
| **success rate** | **258 / 500 = 51.60 %** |
| Wilson 95 % CI | **[47.22, 55.95] %** |
| delta vs paper 53.7 | **−2.10 pp** |
| K1 verdict | **PASS** (pre-registered band [50.7, 56.7] %) |
| wall clock | 2 h 46 m (05:25:47 → 08:12 UTC) |
| **GPU-hours** | **11.27** of card time |
| per-episode cost | mean **81.1 s**, median 87.7 s; mean **409** env steps (0.196 s/step) |

### 1.1 Per-task breakdown

| task | n | succ | rate | Wilson 95 % |
|---|---|---|---|---|
| 0. put both the alphabet soup and the tomato sauce in the basket | 50 | 28 | 56 % | [42.3, 68.8] |
| 1. put both the cream cheese box and the butter in the basket | 50 | 35 | 70 % | [56.2, 80.9] |
| 2. turn on the stove and put the moka pot on it | 50 | 28 | 56 % | [42.3, 68.8] |
| 3. put the black bowl in the bottom drawer of the cabinet and close it | 50 | 24 | 48 % | [34.8, 61.5] |
| 4. put the white mug on the left plate and put the yellow and white mug on the right plate | 50 | 16 | 32 % | [20.8, 45.8] |
| 5. pick up the book and place it in the back compartment of the caddy | 50 | 37 | 74 % | [60.4, 84.1] |
| 6. put the white mug on the plate and put the chocolate pudding to the right of the plate | 50 | 21 | 42 % | [29.4, 55.8] |
| 7. put both the alphabet soup and the cream cheese box in the basket | 50 | 30 | 60 % | [46.2, 72.4] |
| 8. put both moka pots on the stove | 50 | 15 | 30 % | [19.1, 43.8] |
| 9. put the yellow and white mug in the microwave and close it | 50 | 24 | 48 % | [34.8, 61.5] |

The spread is **30 % → 74 %, i.e. 44 pp across tasks** (Spatial: 66–94 %). The suite mean is dominated
by the task mix, which is why the 50-rollouts-per-task protocol and the per-task table are mandatory.

### 1.2 The reproduction is honest about its comparator

`code/compare_official.py`: the **official** upstream script (`run_libero_eval_shard.py`, which differs
from upstream `run_libero_eval.py` only in the task-loop bounds) run on task 0 / episodes 0-9 agrees
with my `base` arm on **9 of 10** episodes (official `1011101011`, mine `1011101111`). That is the same
~1/10 decode-path difference the Spatial phase measured, and its cause is known and in the code: my
decode passes an explicit `attention_mask` where `predict_action` does not, which selects a different
(equally exact) SDPA kernel, so near-tie action tokens can flip. It did not make this harness
pessimistic on that sample (mine 8/10 vs official 7/10). **It matters for the absolute level, not for
any paired comparison**, because every contrast here is between two arms produced by the same code on
identical initial states.

---

## 2. Task 2 — the two pre-registered arms

Both arms: same harness, same checkpoint, same 250 `(task, episode_idx)` pairs (episodes 0-24 of all 10
tasks), same seed, greedy decode except where stated. The comparator is the `base` arm on those same
250 episodes.

### 2.1 Headline (paired)

| arm | mechanism | n | base | arm | **delta** | discordant b/c | McNemar p | paired 95 % CI | p_d | MDE₈₀ |
|---|---|---|---|---|---|---|---|---|---|---|
| **A `vote`** | K=4 samples, τ=1.0, batched; per-dim modal action bin | 250 | 132 (52.80 %) | 134 (**53.60 %**) | **+0.80 pp** | 49 / 47 | **0.919** | **[−6.80, +8.40] pp** | 0.384 | 11.25 pp |
| **B `reanchor`** | stuck detector → open-gripper retreat → resume | 250 | 132 (52.80 %) | 130 (**52.00 %**) | **−0.80 pp** | 6 / 8 | **0.791** | **[−3.60, +2.00] pp** | 0.056 | 4.26 pp |

Neither arm satisfies the pre-registered beat criteria (`VALIDATION.md` §5.5). Both point estimates are
at or below 53.7 in any comparable reading; both paired CIs contain 0; the per-task directions are
inconsistent for A and flat for B (§2.2). The two arms' *absolute* levels (53.60 %, 52.00 %) are on a
250-episode subset whose own baseline is 52.80 %, so they are not directly comparable to the paper's
53.7 (measured over 500 episodes on this suite with a reproduced baseline of 51.60 %); if the measured
paired effect is carried to the full protocol, arm A extrapolates to ≈ 52.4 % and arm B to ≈ 50.8 %.
That is an extrapolation, not a measurement, and it is labelled as one.

**The two nulls are not equally informative, and that distinction is the useful part:**

* Arm B's null is **tight**. With `p_d` = 0.056, its CI [−3.60, +2.00] excludes any improvement larger
  than **2.0 pp** and any harm larger than 3.6 pp. Re-anchoring is *ruled out* as a meaningful
  improvement on this benchmark, not merely unproven.
* Arm A's null is **loose**. With `p_d` = 0.384, its CI [−6.80, +8.40] only excludes improvements above
  **8.4 pp**. A genuine +2 to +3 pp voting effect would not have been detectable at this n — exactly the
  Spatial situation, and the reason the MDE must be quoted next to the number.

### 2.2 Per-task (all 10 tasks, n=25 each)

Arm A `vote`:

| task | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|---|
| base | 15 | 20 | 15 | 12 | 7 | 19 | 10 | 15 | 7 | 12 |
| vote | 11 | 20 | 18 | 11 | 11 | 18 | 12 | 17 | 9 | 7 |
| delta pp | **−16** | 0 | +12 | −4 | **+16** | −4 | +8 | +8 | +8 | **−20** |
| McNemar p | 0.39 | 1.0 | 0.55 | 1.0 | 0.34 | 1.0 | 0.75 | 0.69 | 0.77 | 0.27 |

Sorted deltas: −20, −16, −4, −4, 0, +8, +8, +8, +12, +16 → **median +4.0 pp**, 6 tasks up / 3 down /
1 flat. The positive median is a real descriptive fact and is reported as such, but it is carried by
four tasks at +8 to +16 while two tasks lose 16 and 20 — the sign test on 10 tasks is p = 0.51, and the
pooled paired test is p = 0.92. **A median-of-tasks reading of this table would be a mistake**, which
is why the pooled paired test, not the task median, is the pre-registered statistic.

Arm B `reanchor`:

| task | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|---|
| base | 15 | 20 | 15 | 12 | 7 | 19 | 10 | 15 | 7 | 12 |
| reanchor | 14 | 20 | 16 | 12 | 7 | 19 | 10 | 14 | 6 | 12 |
| delta pp | −4 | 0 | +4 | 0 | 0 | 0 | 0 | −4 | −4 | 0 |
| McNemar p | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |

Seven of ten tasks are **exactly** unchanged: on this suite the policy nearly always takes the same
actions with the controller as without it. Total discordant episodes over 250 pairs: **14**.

### 2.3 Arm B mechanism: the failure mode is real, common, and not fixable by retreating

The stuck detector fired in **78 of 250 episodes (31.2 %)**, mean 0.408 escapes/episode. It is finding
the right episodes: base success on those 78 episodes is **28.2 %** versus **64.0 %** on the 172 where it
did not fire. But the retreat does not rescue them:

| | success |
|---|---|
| escaped episodes (n=78), arm B | **25.6 %** |
| escaped episodes (n=78), base | **28.2 %** |
| non-escaped episodes (n=172), both arms | **64.0 %** |

Rescued 6 (base fail → arm success, escape fired), killed 8 (base success → arm fail, escape fired):
a net of **−2 episodes**, i.e. the open-loop retreat is a coin flip that lands slightly on the wrong
side. The useful negative: *the "pushing and nothing moves" trap is a genuine and frequent long-horizon
failure mode on LIBERO-Long, and a 10-step open-gripper retreat does not recover from it.* The failure is
not a transient local trap that re-observation fixes.

### 2.4 Arm A mechanism: what the vote does to the action

Gate G1, measured on 40 real Long observations before any rollout (`code/probe_variation_long.py`):
at τ = 1.0, K = 4, the vote changes at least one non-gripper token on **50.0 %** of steps (Spatial:
40.0 %), 100 % of sampled tokens are legal, and the gripper flips on 0 %. The vote therefore genuinely
moves this checkpoint — and yet the outcome does not move.

`code/diag_vote_long.py` walked a real trajectory comparing greedy and vote actions on 30 steps:
mean L2 difference 0.038 on a mean action magnitude of 0.437, but the worst step differed by 0.46
(greedy `[0.107, −0.002, 0.007]` vs vote `[0.002, −0.460, 0.000]`, 6 of 7 bins different). So the vote is
usually a small perturbation and occasionally a large one; on a 520-step task those large ones are
plausible sources of both the 49 gains and the 47 losses, and they cancel.

---

## 3. Task 3 — statistics that can actually resolve

### 3.1 What was resolvable, stated before the main run

The a-priori grid was computed and staged in `VALIDATION.md` §4 before any rollout
(`logs/power_long_apriori.json`), over `p_d` ∈ [0.05, 0.25]. It bracketed Spatial's measured 0.18 but
**not** Long's, which is the honest failure of that pre-registration and is reported as such. The
measured discordances and their MDEs (`code/mde_report.py`, `logs/mde_report.txt`):

| paired n | p_d=0.18 (Spatial) | p_d=0.25 | **p_d=0.384 (arm A, measured)** | p_d=0.44 | **p_d=0.056 (arm B, measured)** |
|---|---|---|---|---|---|
| 250 (this run's arms) | 7.76 | 9.08 | **11.25** | 12.04 | **4.26** |
| 500 (published protocol) | 5.49 | 6.41 | **8.47** | 8.47 | **3.07** |
| 1000 (hard ceiling) | 3.86 | 4.51 | **5.96** | 5.96 | **2.15** |

**The answer to the question asked:** LIBERO-Long caps at **1000 paired episodes** (10 tasks × 100
initial states — verified: each `libero_10/*.init` holds 100 states, the published protocol reads the
first 50, so episodes 50-99 are a second, unpublished, harder stratum that this run did not use). At the
discordance voting actually shows, that ceiling resolves **5.96 pp** and the published 500-episode
protocol resolves **8.47 pp** — *worse* than Spatial's 5.49/3.86 pp at its own discordance, despite Long
having far more headroom. Reaching 80 % power for a 3 pp effect on Long would need **n ≈ 3,500**
(power 0.75 at n=3,000 and 0.86 at n=4,000, `code/check_claims.py`), i.e. **3.5x the benchmark's
ceiling**.

### 3.2 The tests

All paired on `(task_id, episode_idx)`: exact two-sided McNemar on the discordant pairs, paired
bootstrap 95 % CI (10 000 resamples, seed 12345), Wilson CI on each level. Implemented in
`code/analyze_long.py`, assembled by `code/final_report.py`. No comparison in this document is between
two independent proportions.

---

## 4. Kill rules and gates — what fired and what did not

| rule | outcome |
|---|---|
| **K1** comparator reproduction | **PASS** — 51.60 % inside [50.7, 56.7] |
| **K2** arm kill (first 100 paired episodes > 15 pp below base) | **did not fire for either arm.** At the pre-registered point (tasks 0-3, n=96/97): vote −2.08 pp, reanchor +0.00 pp. Recorded at 09:02Z, before the final sample. |
| **K3** integrity | **no exceptions, NaNs or non-finite actions** in any arm; 250/250 records per arm with 0 duplicate keys |
| **K4** budget (≈4 GPU-h per arm) | **exceeded and declared.** Arms measured 5.72 (A) and 4.64 (B) GPU-h against a pre-registered ≈4.2 based on a 60 s/episode assumption; the real cost is 81-82 s/episode (§5). The comparator is 11.27 GPU-h by construction (the published protocol is 500 episodes) and exceeds the per-arm cap for that reason alone. |
| **K5** extension to n=500 | **not run** — see §6.3 |
| G1 arm A variation gate | PASS (50.0 % disagreement, 100 % legal) |
| G1 arm B mechanical gate | PASS (escape raises eef +0.0877 m, opens the gripper, moves no object; 8/8 unit tests) |

---

## 5. Cost, measured

**Decode cost, interleaved on one idle GPU, same observation, 40 alternating repetitions**
(`code/bench_cost_long.py`, `logs/bench_cost_long.json`):

| decode | median latency | multiplier |
|---|---|---|
| greedy (K=1) | 0.1374 s | 1.000x |
| **vote K=4 batched** | 0.1558 s | **1.134x** |

This replicates agent B's Spatial measurement (1.135x) to three decimal places on a different
checkpoint and benchmark — batched K=4 is nearly free, and the cost claim is method-level, not
suite-level.

**Rollout-level wall clock is not a cost measurement here and is not quoted as one.** The arms ran in
different load windows: the baseline averaged 81.1 s/episode, arm A 82.4 s and arm B 66.9 s, and the
ceiling-limited subset (only episodes that ran the full 530 steps, so episode length is held fixed)
gives arm A/base = 0.98x and arm B/base = 0.80x — both of which contradict the interleaved benchmark
because arm B simply ran later on less-loaded cards. GPU 7 was shared with a third-party job at 100 %
utilisation for most of the baseline and ran 1.61x slower than GPU 4 on the identical protocol.

**Arm B's real cost is 1.0x on decode plus ~1 % extra simulator steps**: 0.408 escapes/episode × 10
steps = 4.1 extra steps on a 409-step mean episode.

**Contention**: host load average ranged 20–55 during the baseline (192 cores) and GPUs 5 and 7 were
continuously at 90–100 % utilisation from third-party jobs. Recorded per episode in the diag JSONLs;
the per-GPU shard table in §1.3 is the evidence.

---

## 6. Deviations, all declared

1. **Video recording disabled** (`--ab_save_videos False`). Not part of the measured quantity; upstream
   writes one mp4 per 520-step episode. Declared in `VALIDATION.md` before launch.
2. **The comparator exceeds the per-arm budget** (11.27 GPU-h vs the brief's ~4): the published
   protocol is 500 episodes and cannot be shortened without ceasing to be the published protocol.
3. **K5 (extension to n=500) was not run.** The pre-registration made it conditional on the host still
   being healthy after both arms; at the point both arms reached n=250 the run had consumed ~22 GPU-h
   over 5.5 h of wall clock with two cards permanently shared, and a further 500 episodes would have
   added ~3 h for a design whose MDE at arm A's discordance is 8.47 pp — it would not have changed the
   verdict, only the CI width. **Declared as an unrun pre-registered stage, not as a completed one.**
   Arm A's result therefore stands at n=250 with its MDE of 11.25 pp, and that limit is stated with it.
4. **K2's parenthetical was wrong for 25 episodes/task** and was fixed before any arm data existed
   (`logs/launch.log`, 05:33Z): the kill test was applied at 100 paired episodes = tasks 0-3, not
   tasks 0-1. It did not fire either way.
5. **Scheduler changed from fixed shards to a dynamic per-task queue** before any arm rollout, to
   balance two cards at 90-100 % third-party utilisation against two at ~35 %. Arms, parameters,
   sample size and pairing unchanged; only placement changed.
6. **A third arm was proposed and withdrawn, never run.** I mis-read the vote arm as "0 successes" from
   a `grep` whose quoting the shell had stripped, briefly designed a margin-gated repair arm (C), and
   wrote a pre-registration for it. The analysis script showed the truth (7/14 vs base 11/14,
   −28.6 pp, p = 0.22) before any rollout was stopped or started; arm C was withdrawn and the record
   is kept in `VALIDATION_GVOTE.md` and `logs/launch.log` (07:42Z). No arm was killed on the false
   number and no data were affected. The margin diagnostic that motivated it is still reported (§2.4).
7. **The a-priori power grid underestimated Long's discordance** (0.05–0.25 vs the measured 0.384).
   Declared in §3.1; the reported MDE uses the measured values.
8. **`obs["object-state"]` is not a clean progress signal** (it contains eef-relative entries), and the
   first draft of arm B's pre-registration had the env gripper convention backwards (+1 = close, not
   open). Both were caught by `code/smoke_escape.py` before any rollout.
9. **The harness gained an unused `gvote` branch** after launch (sha256 `de632215…` in
   `logs/launch.log`). Additive only; `base`, `vote` and `reanchor` code paths are unchanged, and the
   baseline shards already running were started from the previous file.

---

## 7. What this establishes, and what it does not

**Establishes:**

* On this host, with one harness, OpenVLA on LIBERO-Long scores **51.60 %** (258/500) — the comparator
  every claim above is measured against, 2.1 pp below the paper and inside a pre-registered ±3 pp band.
* **Consensus voting does not improve LIBERO-Long.** Point estimate +0.80 pp over 250 paired episodes,
  p = 0.92, CI [−6.80, +8.40], at 1.134x decode cost. It is not a small win; it is a null whose CI
  excludes only improvements above ~8.4 pp.
* **Progress-gated re-anchoring does not improve LIBERO-Long**, and this one is a *tight* null: −0.80 pp,
  CI [−3.60, +2.00], with the intervention verifiably operating (escapes in 31.2 % of episodes, aimed at
  episodes whose base success is 28.2 % vs 64.0 %) and netting 6 rescues against 8 kills.
* **LIBERO-Long's ceiling on resolvable effect size is ~6 pp**, and the published protocol resolves
  ~8.5 pp — it is a *worse* instrument than Spatial for small effects, not a better one, because its
  baseline sits near 50 % and its paired discordance is 2.4x larger.

**Does not establish:**

* That voting is useless in general. On Long the samples agree on ~62 % of steps and the effect is a
  wash; this run cannot exclude a +2 to +3 pp effect (MDE 11.25 pp at n=250).
* Anything about episodes 50-99 of each task (the 500 never-run states). They remain the only way to
  reach n=1000 on this suite, and on Spatial that stratum turned out to be harder and not exchangeable.
* Any level claim about the *official* harness beyond what §1.2 measured: 9/10 episode agreement on one
  task, with the residual attributable to an explicit `attention_mask` in the decode path.

---

## 8. Files

| file | what |
|---|---|
| `VALIDATION.md` | protocol, one-harness rule, sample ceiling, a-priori power, analysis plan, shared gates |
| `VALIDATION_VOTE.md` | arm A pre-registration (G1 gate, K=4/τ=1.0 fixed, H1-H4, kill rules) |
| `VALIDATION_REANCHOR.md` | arm B pre-registration (mechanism, detector thresholds, escape, H1-H4) |
| `VALIDATION_GVOTE.md` | arm C — **withdrawn before running**, kept as a record |
| `code/run_long_ab.py` | **the one harness**: `base`, `vote`, `reanchor` (+ unused `pmd`, `gvote`) |
| `code/vla_tools.py` | agent B's decode machinery, copied byte-identically (256-token mask, batch patch, vote agg) |
| `code/power_long.py`, `code/mde_report.py` | exact McNemar power / MDE (`logs/power_long_apriori.json`, `logs/mde_report.txt`) |
| `code/probe_variation_long.py` | arm A gate G1 on Long (`logs/probe_variation_long.json`) |
| `code/smoke_escape.py`, `code/test_reanchor.py` | arm B mechanical gate + 8/8 controller unit tests |
| `code/diag_vote_long.py` | what the vote does to the action (`logs/diag_vote_long.json`) |
| `code/compare_official.py` | harness cross-check vs the official script (9/10) |
| `code/analyze_long.py`, `code/final_report.py` | every paired statistic (`logs/final_report.json`, `logs/final_report.md`) |
| `code/bench_cost_long.py` | interleaved decode-cost benchmark (`logs/bench_cost_long.json`) |
| `code/dispatch.sh`, `code/gpu_queue.sh`, `code/status.sh` | the work queue and health checks |
| `logs/diag_{base_full,vote_n250,reanchor_n250}__t*.jsonl` | per-episode records: success, steps, wall clock, escapes, margins |
| `logs/launch.log` | timestamps, sha256s, GPU map, every decision and deviation as it happened |
| `logs/eval/EVAL-*.txt` | the raw harness logs in the upstream format |
