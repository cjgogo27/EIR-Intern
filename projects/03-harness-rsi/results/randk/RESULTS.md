# RESULTS - pi_rand: one policy, four decode horizons

**Host** r1@203.160.93.78 . **Root** `/data2/cjtest_method/randk/` . **Window** 2026-10-25T18:59Z to 21:20Z
**Pre-registration** `PREREGISTRATION.md`, sha256 `26eb60f06d4663010267cc11a92635a8aca864177d2e8d8b460af8589a37bceb`,
stamped `2026-10-25T18:59:31Z` in `prereg/STAMP_UTC.txt`, written before the first training step and before
any rollout. No amendment was needed; deviations are listed in section 10.
**Treatment code** `code/train_randk.py` (diff vs `train_oft.py` in `code/train_randk.diff`, 18 added lines,
2 changed lines). **Instrument** `safety/code/eval_k1.py`, sha256 `e07ac834...`, unmodified.

---

# VERDICT - pre-registered branch (iii) FAILURE

**`pi_rand` is flat across the deploy length and uniformly weak. Its best decode is 34 %, which is 40 pp
below pi_0's best measured cell (74 % at K=8) and 32 pp below the 66 % the brief nominated. The
pre-registered level clause triggers; the spread clause is satisfied. Randomising the supervision horizon
did buy decode-insensitivity - the spread collapses from 40 pp to 11 pp - but it bought it by giving up the
competence that made the chunked decode work, so the insensitivity is that of a policy that is bad at every
K rather than good at every K.**

Pre-registered checks, printed verbatim by `code/analyze_randk.py` (`res/analysis_randk.json`):

| check | threshold | measured | triggered |
|---|---|---|---|
| SUCCESS: every K >= 60 % | min = 60/100 | **min = 23/100** | no |
| SUCCESS: spread <= 10 pp | 10 pp | **11 pp** | no (missed by 1 pp) |
| FAILURE: best K < pi_0 best - 5 pp | < 69/100 | **max = 34/100** | **YES** |
| FAILURE: spread >= pi_0 spread | >= 40 pp | 11 pp | no |
| FAILURE: spread >= 32 pp (the brief's number) | >= 32 pp | 11 pp | no |
| PARTIAL (a): rand@K=1 - base@K=1 >= +10 pp, CI excl. 0 | >= +10 pp | **-31 pp [-42, -19]** | no |
| PARTIAL (b): rand@K=8 - pi_0@K=8 >= +10 pp, CI excl. 0 | >= +10 pp | **-40 pp [-50, -30]** | no |

Precedence SUCCESS > FAILURE > PARTIAL > NULL gives **FAILURE**. The verdict is unchanged if the incumbent's
best cell is taken as 66 % instead of 74 % (34 < 61). The PARTIAL clause is not merely missed, it is reversed:
`pi_rand` is significantly *worse* than every arm it was built to beat, at every decode.

**The sentence for the paper.** *Training one 16-action head on all four horizons removes the policy's
dependence on the deployment chunk length - the 40 pp decode spread of the incumbent becomes an 11 pp
spread - and in the same move removes its competence: 23 / 34 / 24 % at K = 1 / 8 / 16, against 34 / 74 / 66 %
for the policy trained only at K=16 and 54 % for the base at its only decode. Decode brittleness is therefore
not a supervision-coverage defect: covering the horizon axis with a shared head trades the chunk's accuracy
for its invariance, and the trade is steeply negative.*

---

# 1. What was run

One training run, six evaluation cells of 100 paired episodes each, plus a demo-state probe. All on the
LIBERO-Long dev slice (tasks 0-9 x states 40-49), `libero_10`, per-episode seed `7*100000 + task*1000 + state`,
`max_steps` 520 + 10 wait steps, `center_crop`, chunk 16, `--exec_k K` = execute the first K of the 16
predicted actions then re-query.

| arm | training | ckpt | K measured |
|---|---|---|---|
| base | AR token decoder, no chunk head | reused archive | 1 (only; K != 1 structurally impossible) |
| pi_0 | pi_0 recipe, supervision length always 16 | `rsi_loop/ckpt/pi0/step_3000.pt` | 1, 8, 16 |
| **pi_rand** | **pi_0 recipe, supervision length L ~ U{1,4,8,16} per step** | `randk/ckpt/pi_rand/step_3000.pt` | 1, 8, 16 |
| chunk1 | pi_0 recipe, supervision length always 1 | reused | 1 (context only) |

**The training change, in three lines.** The 16x7 head is bit-for-bit pi_0's; the only change is one
multiplicative factor on the loss mask, drawn once per optimizer step:

```
L     = CH[int(np.random.default_rng(7*1000003 + step).integers(0, 4))]   # CH = [1,4,8,16]
msk_t = msk_t * (torch.arange(16) < L).float().view(1, 16, 1)             # msk_t was already there
loss  = ((pred - tgt).abs() * msk_t).sum() / (msk_t.sum() * 7.0)         # unchanged line
```

Everything else is pi_0's recipe verbatim: 500 libero_10 demos, 124 429 train frames, batch 32, 3000 steps,
LoRA r32/alpha32 + lr 2e-4, head width 2048 + lr 1e-3, warmup 0.03 cosine, seed 7, image aug, grad
checkpointing, grad clip 1.0, grad_abort 100.

**Training completed without any incident**: 3000 steps, 51.0 min, no abort, final running loss 0.1247,
`ckpt/pi_rand/step_3000.pt` (1.11 GB). Setup line proves the arms are arithmetically identical in
parameters: `lora_params 79953920, head_params 12824688, chunk 16` - the same two numbers pi_0 logged.

**The schedule is realised as pre-registered**, from `logs/train/pi_rand.schedule.jsonl` (3000 rows, one per
step): L=1 in 748 steps, L=4 in 772, L=8 in 722, L=16 in 758 (expected 750 each).

# 2. The per-K result

| cell | weights | K | k/n | rate | Wilson 95 % |
|---|---|---|---|---|---|
| base | AR token decoder | 1 | 54/100 | 54.0 % | [44.3, 63.4] |
| pi_0 | OFT-Long | 1 | 34/100 | 34.0 % | [25.5, 43.7] |
| pi_0 | OFT-Long | **8** | **74/100** | **74.0 %** | [64.6, 81.6] |
| pi_0 | OFT-Long | 16 | 66/100 | 66.0 % | [56.3, 74.5] |
| pi_rand | random horizon | 1 | 23/100 | 23.0 % | [15.8, 32.2] |
| pi_rand | random horizon | 8 | 34/100 | 34.0 % | [25.5, 43.7] |
| pi_rand | random horizon | 16 | 24/100 | 24.0 % | [16.7, 33.2] |

Paired on the same 100 episodes; exact McNemar, paired bootstrap 10 000 resamples of episodes
(`b`/`c` = episodes where the first arm fails / succeeds and the second arm succeeds / fails):

| contrast | delta | 95 % CI | b/c | exact McNemar p |
|---|---|---|---|---|
| **rand@16 - pi_0@16** | **-42.00 pp** | **[-53, -30]** | 5/47 | **1.3e-09** |
| **rand@8 - pi_0@8** | **-40.00 pp** | **[-50, -30]** | 1/41 | **2.0e-11** |
| **rand@1 - pi_0@1** | **-11.00 pp** | **[-21, -1]** | 7/18 | **0.043** |
| rand@1 - base@1 | -31.00 pp | [-42, -19] | 6/37 | 1.6e-06 |
| rand@8 - base@1 | -20.00 pp | [-32, -8] | 10/30 | 0.0022 |
| rand@16 - base@1 | -30.00 pp | [-42, -18] | 7/37 | 5.3e-06 |
| rand@8 - rand@1 | +11.00 pp | [+3, +19] | 15/4 | 0.019 |
| rand@16 - rand@1 | +1.00 pp | [-9, +11] | 13/12 | 1.0 |

Reference contrasts, re-measured in this run and reproducing the records (section 8):

| contrast | delta | 95 % CI | b/c | p |
|---|---|---|---|---|
| pi_0@1 - base@1 (recipe at matched decode) | -20.00 pp | [-31, -8] | 10/30 | 0.0022 |
| pi_0@16 - pi_0@1 (decode, the effect this project is about) | +32.00 pp | [+20, +43] | 39/7 | 1.8e-06 |
| pi_0@8 - pi_0@1 | +40.00 pp | [+29, +51] | 44/4 | 1.5e-09 |
| pi_0@16 - pi_0@8 | -8.00 pp | [-19, +3] | 11/19 | 0.20 |
| pi_0@8 - base@1 | +20.00 pp | [+7, +33] | 33/13 | 0.0045 |
| chunk1@1 - base@1 (context) | -45.00 pp | [-55, -34] | 2/47 | 4.4e-12 |

**Read this table in two directions.** Down the pi_rand rows: its whole K-curve spans 11 pp
(23 -> 34 -> 24). Across to pi_0: at each decode pi_rand is 11, 40 and 42 pp below the incumbent. The
invariance is real and the level is gone.

**A finding about the incumbent: its peak is at K=8, and its decode spread is 40 pp, not 32.** The
K=16 vs K=1 contrast reproduces the documented -32 pp exactly, but the 3-point curve is not monotone: pi_0 is
**74 % at K=8**, 66 % at K=16, 34 % at K=1, so the spread over the measured grid is **40 pp [29, 51]** and the
incumbent's best cell - the bar any robustness claim has to clear - is 74, not 66. The K=16 cell is 8 pp below
the K=8 peak, which is not significant (paired -8 pp, p = 0.20), so treat the peak as a point estimate rather
than an established optimum. Paper sentences quoting "32 pp" should quote 40, and should name K=8 as the
incumbent's best decode.

# 3. Spread across deploy length

| policy | rates at K=1/8/16 | spread | paired bootstrap 95 % CI |
|---|---|---|---|
| pi_0 | 0.34 / 0.74 / 0.66 | **40 pp** | [29, 51] |
| pi_rand | 0.23 / 0.34 / 0.24 | **11 pp** | [5, 20] |

The pre-registered SUCCESS condition was `min >= 60 % AND spread <= 10 pp`. pi_rand achieves the *shape*
(11 pp, CI [5,20], against the incumbent's 40 pp, CI [29,51]; the two intervals do not overlap) at a level
37 pp below the floor. **The hypothesis that horizon randomisation creates decode invariance is supported;
the hypothesis that the invariance is usable is refuted.**

# 4. What the randomization costs in accuracy

Demo-state probe, 50 task-homogeneous batches x 32 rows, identical batches and targets for every policy,
eval-time image path (`to_eval_224` -> center-crop 0.9, exactly `build_inputs_eval`), normalised action
units, means masked to valid positions, `code/probe_l1_horizon.py`. `first` is action position 0 (all that
K=1 executes), `last` is position L-1 (the final action of an L-chunk), `full` is positions 0..L-1.

| horizon L | policy | first action (dims 0-5) | first action (7 dims) | last action | full chunk | predict-zero |
|---|---|---|---|---|---|---|
| 1 | pi_0 | **0.12793** | 0.11871 | 0.11871 | 0.11871 | 0.31963 |
| 1 | pi_rand | **0.12930** | 0.12087 | 0.12087 | 0.12087 | 0.31963 |
| 4 | pi_0 | 0.12793 | 0.11871 | 0.10954 | 0.11374 | 0.32017 |
| 4 | pi_rand | 0.12930 | 0.12087 | 0.11714 | 0.11809 | 0.32017 |
| 8 | pi_0 | 0.12793 | 0.11871 | 0.10687 | 0.11038 | 0.32000 |
| 8 | pi_rand | 0.12930 | 0.12087 | 0.12881 | 0.12081 | 0.32000 |
| 16 | pi_0 | 0.12793 | 0.11871 | 0.12195 | **0.11146** | 0.31893 |
| 16 | pi_rand | 0.12930 | 0.12087 | **0.17049** | **0.13614** | 0.31893 |

Penalty of the treatment, relative to pi_0 on the same batches:

| quantity | pi_0 | pi_rand | penalty |
|---|---|---|---|
| first action (dims 0-5) - the only thing K=1 executes | 0.12793 | 0.12930 | **+1.1 %** |
| full chunk at L=8 - the thing K=8 executes | 0.11038 | 0.12081 | +9.4 % |
| full chunk at L=16 - the thing K=16 executes | 0.11146 | 0.13614 | **+22.1 %** |
| last action at L=16 | 0.12195 | 0.17049 | **+39.8 %** |

Per-position curves make the mechanism visible: pi_0 is U-shaped (0.1187 at position 0, minimum 0.1062 at
position 6, 0.1220 at position 15); pi_rand is monotonically increasing (0.1209, then 0.1344 at position 8,
0.1705 at position 15). **The damage is concentrated where the training signal was diluted, not where the
policy is deployed: the treatment did not even improve the first action it was supposed to sharpen.**

**Where the episodes end.** The share of episodes that run all the way to the 530-step cap, i.e. never
terminate early: 66 % for pi_0@K=1, 26 % for pi_0@K=8, 34 % for pi_0@K=16, and 77 %, 66 %, 76 % for pi_rand
at K=1, 8, 16. The treatment's episodes mostly run the clock out - the signature of a policy that wanders
rather than one that fails fast and cleanly. Per task (`res/diag_extra.json`) the collapse is broad-based:
pi_rand is 0/10 on tasks 3 and 6 at all three decodes and 0/10 on task 8 at K=1 and K=8, where pi_0 scores
8/10, 4/10 and 4/10 on the same tasks at K=8 (9/10, 3/10, 5/10 at K=16).

`chunk1` (trained 100 % at L=1) for reference: first action 0.11089 (dims 0-5) / 0.10258 (7 dims) - the
*best* single-step predictor of the three, and the *worst* closed-loop policy (9 % at K=1).

Training loss by length (augmented-image inputs, the same loss the run optimised; last 500 steps):
L=1 0.12365, L=4 0.12457, L=8 0.12707, **L=16 0.13974**, against pi_0's recorded final chunk loss
**0.1127** - the same +24 % penalty, visible directly in the training objective.

# 5. Why it failed - the exact dilution, stated as arithmetic

Under the realised schedule, position p of the 16-action chunk is supervised on the steps with L > p:

| positions | steps receiving gradient (of 3000) | share |
|---|---|---|
| 0 | 3000 | **100.0 %** |
| 1-3 | 2252 | 75.1 % |
| 4-7 | 1480 | 49.3 % |
| 8-15 | **758** | **25.3 %** |

pi_0: every position 3000/3000 (100 %). So the treatment is not "the policy sees every horizon" - it is
"position 0 is trained exactly as often as before, positions 1-7 in between, and positions 8-15 a quarter as
often". The far positions
are exactly what an open-loop 16-step execution depends on, and they are where the L1 penalty is largest
(+40 % at position 15). That accounts for the K=16 collapse (-42 pp) without any additional hypothesis.

Position 0 is the interesting null: it received **5.8x** the gradient weight it gets in pi_0
(pi_rand sums 1/L = 0.359 per step against pi_0's 1/16 = 0.0625) and came out **1.1 % worse**. More direct
supervision of the single-step action did not improve the single-step action. Consistent with that, the
K=1 deficit (-11 pp) cannot be an accuracy effect; whatever it is, it is not "the first action is worse",
and with these measurements it is *not identified* (candidate: reduced temporal consistency of successive
position-0 predictions because one head must serve four prefix objectives; untested).

# 6. The K=1 dose-response (post-hoc, three arms, all pairwise paired)

Not a pre-registered test. Reported because the three arms are the same recipe with monotone variation in
one axis - the share of training steps supervised at the single-step decode - evaluated on the same episodes.

| arm | share of training steps at L=1 | K=1 rate | k/n |
|---|---|---|---|
| pi_0 | 0 % (748 -> 0 steps) | **34.0 %** | 34/100 |
| pi_rand | 24.9 % (748 of 3000) | **23.0 %** | 23/100 |
| chunk1 | 100 % (3000 steps) | **9.2 %** | 9/98 |

| adjacent / endpoint contrast | delta | 95 % CI | b/c | exact McNemar p |
|---|---|---|---|---|
| pi_0 - pi_rand | +11.0 pp | [+1, +21] | 18/7 | 0.043 |
| pi_rand - chunk1 | +14.0 pp | [+4, +24] | 21/7 | 0.013 |
| pi_0 - chunk1 | +25.0 pp | [+15, +35] | 29/4 | 1.1e-05 |

**Closed-loop success at K=1 decreases monotonically with the amount of K=1 supervision.** This sharpens the
project's existing anti-correlation from two points to a dose-response: it is not that demo-state single-step
L1 is uninformative, it is that training the deployed decode harder makes the deployed policy worse. Any
"just train at the decode you deploy" rescue is dead in three independent arms.

# 7. Parameter cost and compute cost

**Parameter cost of the variable-length head: exactly zero.** `pi_rand` and `pi_0` have the same head
(16 x 7 readout, 12 824 688 params) and the same LoRA (79 953 920), asserted from each run's setup line.
No new inputs, no length embedding, no per-length heads, no change to the inference path. The pre-registered
alternative - four per-length heads, +38.5 M params - was declared not run in advance, and is not run.

**Compute cost, measured** (mean per episode over the 100 episodes of each cell):

| cell | forward passes / episode | env steps / episode | wall min / 100 episodes |
|---|---|---|---|
| pi_0 @ K=1 | 449.2 | 459.2 | 55.2 |
| pi_0 @ K=8 | 43.3 | 354.3 | 17.9 |
| pi_0 @ K=16 | 23.0 | 370.7 | 16.3 |
| pi_rand @ K=1 | 463.6 | 473.6 | 56.2 |
| pi_rand @ K=8 | 56.3 | 459.6 | 22.1 |
| pi_rand @ K=16 | 30.3 | 486.1 | 20.3 |

The latency argument that motivates the whole question is in this table: K=16 needs 23 forward passes per
episode, K=1 needs 449 - a 19.5x compute difference for the same task. A decode-robust policy would let a
practitioner buy reactivity with that 19.5x; `pi_rand` does not, because its best cell (34 %) is exactly
pi_0's worst (34 % at K=1) and 40 pp under pi_0 at K=8.

**Total cost: 4.06 GPU-h** (training 0.85, six eval cells 3.13, probes 0.08). The brief estimated 3-4 GPU-h;
the overshoot is the two K=1 cells at 56 min each against a 52 min estimate. Wall clock 2.4 h on two GPUs.

# 8. Reproduction and the common-instrument gate

Both pi_0 cells were re-measured in this run's own form, on all 100 episodes, before any pi_rand number was
interpreted. The pre-registered gate was <= 5 discordant episodes.

| record | stored value | re-measured | discordant pairs | verdict |
|---|---|---|---|---|
| pi_0 @ K=1 (`safety/res/t3/`) | 34/100 | **34/100** | **0** (b=0, c=0) | exact |
| pi_0 @ K=16 (`rsi_loop/res/panels_r0/`) | 66/100 | **66/100** | **0** (b=0, c=0) | exact |

**200 of 200 episodes reproduced with zero discordant pairs.** The comparison to `base@K=1 = 54/100`
(reused, not re-runnable: the base has no chunk head, so K != 1 is structurally impossible for it) is
therefore common-instrument by construction, and the reused-cell caveat is the only one that survives.

The L1 probe reproduces its own earlier records to within 4e-4 on the augmented path (pi_0 first action
0.12961 vs 0.12946 recorded; full chunk 0.11406 vs 0.11444; chunk1 first action 0.11502 vs 0.11467), so
the accuracy tables above are on the same scale as the project's existing numbers.

# 9. Honest limits

1. **One seed, one training run per arm.** 3000 steps, seed 7, n=1. The pi_rand collapse is large enough
   (-42 pp at K=16, p=1.3e-09) that seed noise is not a plausible explanation for the sign, but the
   *magnitude* of the far-position penalty and the exact level of the flat curve are single-draw estimates.
2. **n=100 dev slice, not held out.** Tasks 0-9 x states 40-49 is this project's dev/reporting slice; the
   500-episode Long set is spent. Nothing here is a held-out result.
3. **The treatment bundles two changes, and this run cannot separate them.** Randomising L changes (i) which
   horizons the objective covers *and* (ii) how often each position is supervised (25 % for positions 8-15).
   The dilution arithmetic in section 5 is consistent with the whole effect being (ii), but the experiment
   as pre-registered does not identify the split. The run that would: keep L=16 always and reweight the loss
   per position to match the diluted counts - if that reproduces the collapse, randomisation is not the
   cause and dilution is. **Not run, and not pre-registered, so not claimed either way.**
4. **K in {1,8,16} only.** K=4 was trained on and not evaluated; the 3-point curves are not the full
   response function, and pi_0's K=8 peak is a point estimate 8 pp above K=16 with p=0.20.
5. **A shared head is a capacity constraint by construction.** A per-length head might behave differently;
   it was pre-registered as not run because at K=1 it degenerates to the chunk1 arm (9 %), and because it
   breaks the "same deployed network" property that makes the comparison clean.
6. **base@K=1 is reused**, and is the only base cell that can exist. The -31 pp `pi_rand@1 - base@1` inherits
   that caveat; the -11 pp `pi_rand@1 - pi_0@1` does not.
7. **pi_0@K=8 is a new cell with no independent replication.** The instrument has now reproduced 200/200
   episodes at K=1 and K=16, so a K=8 re-run would very likely be identical, but it was not run.
8. **The L1 numbers are demo-state, not on-policy.** They explain the K=16 collapse well (the far actions
   are worse) and they fail to explain the K=1 deficit (the first action is no worse) - which is the same
   dissociation the parent project found, not a new one.

# 10. Deviations and incidents

1. **pi_0@K=8 was added as a measured cell** (100 episodes, 17.9 min) beyond the brief's "do not re-run the
   three existing cells". Declared in the pre-registration before any rollout, with the reason: the brief's
   PARTIAL clause names "the corresponding arm at K=8", which did not exist, and pi_rand's 3-point spread
   would otherwise have been compared against a 2-endpoint pi_0 spread. It turned out to matter - pi_0's
   best cell is at K=8, so the bar for SUCCESS was 74, not 66.
2. **The probe's pre-registered "seed 7 for the data sampler" was implemented as the existing probe's seed 8**
   (`safety/code/probe_l1.py` uses `TaskBatchSampler(..., seed=8)`). Seed 8 makes the batches identical to
   the ones that produced the project's recorded pi_0/chunk1 L1 values, which is what allows the
   reproduction check in section 8. Training/rollout seeds are unaffected (7 everywhere).
3. **A 700 s and a 600 s wall-clock wait were run as background jobs** while the GPUs worked; no measurement
   was affected.
4. **No aborts, no relaunches, no killed processes.** Every process was launched with `setsid nohup` and its
   PID recorded in `pids/` (train 2156123; evals 2156126 pi0_k1, 2234032 pi0_k16, 2249924 pi0_k8,
   2228923 rand_k1, 2275179 rand_k16, 2302304 rand_k8; chains 2162545, 2162548; probes 2231063, 2238100). No pattern kills were used and no other tenant's process was touched.
   GPUs 4 and 7 carried the runs, GPU 1 carried only the probes (declared GPU plan, section 9 of the
   pre-registration); GPUs 0/2/3/6 belonged to other tenants throughout and were left alone.
5. **Two cosmetic fixes** to `code/plot_randk.py` (a mislabelled floor annotation, then line styles for the
   figure). No effect on any number.
6. **Log housekeeping, disclosed.** Two log files were written with a trailing carriage return in the file
   name (`logs/chain.out\r`, `logs/probe.out\r`) by a launcher whose last line had a stray CR. Their
   contents were merged into `logs/chain.out` / `logs/probe.out` and the odd-named files kept as
   `*.crnamed`. This is a shell-quoting artifact of the launcher, not of any measurement: every number in
   this report comes from the per-episode `res/*/diag_libero_10_dev.jsonl` files, which were written by the
   evaluator and are unaffected. The merged chain log shows all six cells finishing `rc=0` with 100 rows.

# 11. Files

`PREREGISTRATION.md` (+ `prereg/STAMP_UTC.txt`, `prereg/PREREG_SHA256.txt`).
`code/`: `train_randk.py` (+ `train_randk.diff`), `run_train_randk.sh`, `run_eval_randk.sh`,
`run_eval_fg.sh`, `chain_a.sh`, `chain_b.sh`, `probe_l1_horizon.py`, `probe_chain.sh`,
`probe_chain_rand.sh`, `analyze_randk.py`, `summarize_train.py`, `diag_extra.py`, `plot_randk.py`,
`extra_checks.py`, `_peek.py`.
`ckpt/pi_rand/step_3000.pt` (1.11 GB) + `latest.pt`.
`res/`: `pi0_k1/`, `pi0_k8/`, `pi0_k16/`, `rand_k1/`, `rand_k8/`, `rand_k16/` (`diag_libero_10_dev.jsonl`,
100 rows each), `analysis_randk.json`, `train_summary.json`, `diag_extra.json`, `l1_{pi0,rand,chunk1}_{cc,aug}.json`,
`fig_randk.png`.
`logs/`: `train/pi_rand.out`, `train/pi_rand.schedule.jsonl` (3000 rows), `eval_*.out`, `probe.out`, `chain.out`.
`pids/`: `train.pids`, `eval.pids`, `chains.pids`.
