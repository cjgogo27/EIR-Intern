# RESULTS — the RSI loop on an untouched benchmark

**Host** r1@203.160.93.78 · **Root** `/data2/cjtest_method/rsi_loop/` · **Run window** 2026-10-25
07:25Z → 15:50Z · **Pre-registration** `PREREGISTRATION.md` (sha256 `87753cc0…`, 07:39Z) and
`AMENDMENT1/2/3.md` (ascent objective, fast-loop threshold, working guard + real-RSI coupling).

---

## VERDICT

1. **Phase A base rate: 106 / 600 = 17.67 %, Wilson [14.82, 20.92]**, on LIBERO-PRO's four
   data-level perturbation suites (object / position / language / task) x 10 tasks x 15 states,
   OpenVLA-7B `libero-10` checkpoint, K=1 greedy, 520 max steps. **This is not the 49.5 % the brief
   expected**; the published 600-episode number does not reproduce on the four HF content-perturbation
   suites. Two of the four suites sit at the floor (`libero_10_swap` 0/150, `libero_10_task` 3/150),
   which is consistent with the LIBERO-PRO paper's own reported 0.0 % collapse for OpenVLA under
   position/task perturbation.
2. **The loop produced fuel and failed at the weight update.** Round 1 (400 stratified episodes under
   pi_0's own proposed distribution) yielded **105 strict-admitted corrections** at a **13.83 %
   [11.56, 16.47] strict rate** (759 verified triggers, 1,428 triggers, 3,036 candidates, 32.0 %
   validity). **Six retrain variants were run; every one collapsed the policy** (guard panel 74 % ->
   0-32 %; -74 to -42 pp, all p <= 1e-4) and **the guard rejected all six**. There is therefore no
   accepted pi_1, **Delta_1 is negative (not undefined: the update made the policy worse), and neither
   RSI nor plain SI is demonstrated.**
3. **The final held-out number is +10.83 pp over the Phase A base — but it is the recipe's transfer,
   not the loop's gain.** After every update was rejected the final policy is the starting pi_0
   (OFT-Long, K=16). On the same PRO-600 episodes it scores **171/600 = 28.50 % [25.03, 32.24] vs
   106/600 = 17.67 %**, paired **+10.83 pp [+7.33, +14.33], b=93 c=28, p=2.4e-09**, exceeding the
   +3 pp target. **The RSI loop contributed nothing to that number**: no candidate survived the
   guard, so the gain belongs to the K=16 OFT recipe and its transfer, not to self-improvement.
4. **What the loop establishes:** the pipeline can *generate* verified self-corrections (13.8 %
   strict, against a 32 % validity-only rate — the gap is the result), and those corrections are
   **not usable as behaviour-cloning targets** at the recipe's learning rates: 105 corrective chunks
   (0.2 % of the demonstration volume) are enough to destroy the policy within 100 head-only steps.
   Gain per 100 new corrections is **-19 to -55 pp**, monotonically worse the longer the update runs.
   That is the honest RSI-specific null: the improver did not improve itself, and its self-generated
   data actively harmed it. The positive transfer result (+10.83 pp) is the *ceiling this loop was
   trying to climb from*, not evidence for it.

---

## 1. Phase A — LIBERO-PRO base rate (the denominator)

**Suite** (declared before rollout): `libero_10_lan`, `libero_10_object`, `libero_10_swap`,
`libero_10_task` (the four data-level perturbation dimensions the HF release ships), 10 `libero_10`
tasks each, init states **0-14**, = **600 episodes**. The paper's own protocol is 50 states/task
(2,000 episodes, ~48 GPU-h); 600 was chosen to match the cited 297/600 denominator and the budget.
The fifth published dimension (`env`, scene replacement) is excluded: HF does not ship `libero_10_env`
bddl/init data and the PRO README warns environment replacement can move table objects randomly.

**Protocol**: OpenVLA-7B `openvla-7b-finetuned-libero-10`; arm `base` (released autoregressive token
decode, K=1 greedy); harness `code/run_pro_ab.py`, byte-identical to the established OFT instrument
(sha256 `52cf982b…`) except three declared changes (ROOT path, `max_steps=520` for `libero_10_*`, and
the action un-normalisation key `libero_10`); `center_crop=True`, `num_steps_wait=10`, per-episode
seed `7*100000+task*1000+state`; vendored LIBERO with the PRO bddl/init data and a BDDL-language
patch (mandatory for the `_lan`/`_task` suites). 600/600 episodes completed; no exceptions.

| suite | n | k | rate | Wilson 95 % |
|---|---|---|---|---|
| libero_10_lan (instruction) | 150 | 62 | 41.33 % | [33.77, 49.33] |
| libero_10_object (object) | 150 | 41 | 27.33 % | [20.83, 34.96] |
| libero_10_swap (position) | 150 | 0 | 0.00 % | [0.00, 2.50] |
| libero_10_task (task logic) | 150 | 3 | 2.00 % | [0.68, 5.71] |
| **all** | **600** | **106** | **17.67 %** | **[14.82, 20.92]** |

Per-task table (60 episodes/task, 10 per suite): tasks 0-9 = 16.7, 36.7, 16.7, 16.7, 21.7, 15.4,
24.4, 24.4, 15.6, 8.9 %. Full table in `logs/phaseA/PHASE_A_TABLE.md`.

**Gate**: base rate 17.67 % << 85 %, so Phase B proceeded. The one-episode pipeline smoke (07:36Z,
`libero_10_lan` task 0 state 0, failure in 530 steps) is excluded from the denominator.

---

## 2. Phase B — the loop as pre-registered, then as amended

Seed policy **pi_0**: OFT LoRA (r=32, alpha=32) + K=16 continuous chunk head, trained from
`openvla-7b-finetuned-libero-10` on the 500 LIBERO-Long demonstrations for 3,000 steps (the segment
writes only at its end; the established 2k-vs-5k comparison says the 3k endpoint is
performance-equivalent to the 2k point). **pi_0 dev: 66/100 = 66.0 %** on Long states 40-49
(per-task 30-90 %).

**Real-RSI coupling (AMENDMENT3).** Each round begins with the current policy's *own* failure
analysis emitted as `runs/proposal_r<r>.json`: task weights from its per-task failure counts, a state
pool, the corrective perturbation scale, the next episode count and a written rationale. Round r+1
collects practice data under **pi_r's proposal**. The RSI test is **gain per 100 new corrections**
(flat/rising = the improver improved; decaying = self-training with diminishing returns).

pi_0's proposal (`runs/proposal_r0.json`): "Round 0 policy failed 34/100 episodes. Per-task failures:
t0 3/10, t1 2/10, t2 3/10, t3 1/10, t4 4/10, t5 4/10, t6 7/10, t7 2/10, t8 5/10, t9 3/10. Per-state
failures: s40 3/10, s41 3/10, s42 2/10, s43 3/10, s44 2/10, s45 3/10, s46 3/10, s47 6/10, s48 3/10,
s49 6/10." -> 400 episodes, weights t6 0.182, t8 0.136, t4/t5 0.114, ..., states 40-49.

**Panels (AMENDMENT3).** The pre-registered Spatial guard measured **0/250** on pi_0 (floor effect)
and was retired as measured. Replaced by two strictly disjoint in-distribution Long panels:
**guard = tasks 0-9 x states 40-44 (50 eps)**, **reporting = tasks 0-9 x states 45-49 (50 eps)**.
pi_0: guard 37/50 = 74 %, reporting 29/50 = 58 %.

**Trigger/verification**: every 8th chunk boundary (a pre-registered fast-loop parameter; stride 4
would have cost ~2.5 h/round at 5.5 s per continuation), M=4 corrective chunks, each a smooth
sigma=0.05 Gaussian perturbation of the greedy normalised chunk with a per-trigger seed, branch
continued to episode outcome with identical continuation seeds; admit iff the arm's own continuation
fails and >= 1 corrective succeeds. Corrections are *not* executed during collection, so practice
stays on-policy. Fast loop every 20 episodes (stride/margin/horizon), all trajectories logged.

---

## 3. Round 1 — data generation

400 episodes under pi_0's proposal (workers 103/102/99/96), Long tasks 0-9 x states 40-49.

| quantity | value |
|---|---|
| episodes / success | 400 / 256 (**64.0 %**, stratified toward pi_0's failures) |
| chunk boundaries | 1,428 |
| trigger verifications | 759 |
| corrective candidates | 3,036 |
| validity (deterministic, in-envelope, non-degenerate) | 972/3,036 = **32.0 %** [30.4, 33.7] |
| strict admissions (triggers) | **105** |
| **strict admission rate** | **105/759 = 13.83 % [11.56, 16.47]** |
| corrections written | **105** (one per admitted trigger) |
| n_succ distribution over verified triggers | 0: 205, 1: 34, 2: 24, 3: 20, 4: 3 |
| fast-loop updates | 18 (stride stayed 8 except two workers dropping to 4 after 0 % windows; margin 1 except one worker at 2; horizon switch drifted 0.7 -> 0.9) |

**Provenance of the 105 corrections** (task: count): t0 7, t1 0, t2 18, t3 0, t4 5, t5 0, t6 29,
t7 3, t8 20, t9 23. **Zero corrections came from tasks already above 80 %** (only t3 was at 90 %, and
it produced none). The corrections are concentrated where the policy actually fails.

**Validity vs strict is the first real result**: validity-only filtering admits 32 % of candidates;
the strict matched-contrastive rule admits 3.5 % of candidates (105/3,036). The 91 % validity figure
from the earlier boundary study does not transfer to this generator (different corrective
distribution and a stricter envelope check), and even it would have been 9x too permissive.

---

## 4. The weight update — six variants, all rejected

All variants retrain **from the same pi_0** on demonstrations + the 105 corrections (batch 32, 80 %
corrections / 20 % demo anchor unless noted), LoRA r=32, then are evaluated on the guard and
reporting panels paired episode-for-episode against pi_0.

| variant | steps | LoRA lr | image aug | demo targets | guard | report | guard delta | p | decision |
|---|---|---|---|---|---|---|---|---|---|
| round_1 `step_1000` | 1000 | 2e-4 | no | **un-normalised (bug)** | 0/50 | 0/50 | -74 pp | 1.5e-11 | reject |
| round_1b `step_400` | 400 | 2e-4 | no | normalised | 2/50 | 2/50 | -70 pp | 5.8e-11 | reject |
| retryA `step_300` | 300 | 2e-4 | yes | normalised | 2/50 | 2/50 | -70 pp | 5.8e-11 | reject |
| retryC `step_100` | 100 | **0 (head only)** | yes | normalised | 16/50 | 19/50 | **-42 pp** | 1.0e-04 | reject |
| cand500 (bug variant) | 500 | 2e-4 | no | bug | 0/50 | 0/50 | -74 pp | 1.5e-11 | reject |
| cand200 (bug variant) | 200 | 2e-4 | no | bug | 0/50 | 1/50 | -74 pp | 1.5e-11 | reject |

The first three and the bug variants are the same failure; the useful comparison is **retryC**: even
100 steps of *head-only* training on 105 corrections at lr 2e-4 costs **42 pp on the guard** and
20 pp on the reporting panel. Training loss fell only from 0.16 to 0.125, so this is not classical
overfitting to a converged objective — the policy is extremely brittle to small decoder changes, and
a 16-step corrective chunk target teaches local perturbations that break the global action sequence.

**Gain per 100 new corrections** (reporting panel): -19.0 pp (retryC, the gentlest), -51.4 pp
(retryA), -55.2 pp (the longest). Negative at every setting; the more the loop trains on its own
corrections, the worse it gets.

**Consequence for the RSI criterion**: no candidate passed the guard, so pi_1 = pi_0 (rollback).
Delta_1 = succ(pi_1) - succ(pi_0) = 0 on the accepted path while the *attempted* update was -42 to
-74 pp; the slope criterion (Delta_2 >= 0.8 Delta_1) is not evaluable, and the honest reading is
**no SI and no RSI**. The loop's own kill criterion "guard rejects two consecutive updates -> stop"
was reached within one round because every one of six candidates was rejected; running further rounds
on the same correction distribution would be rounds on noise.

---

## 5. Data accounting (the paper's core figure, reported even though the curve is null)

| round | new corrections | cumulative | % of 500 demo trajectories | reporting-panel SR | delta vs pi_0 | gain / 100 new |
|---|---|---|---|---|---|---|
| 1 | 105 | 105 | 21.0 % | 38 % (retryC) / 4 % (retryA) / 0 % (1000-step) | -20 to -58 pp | -19 to -55 pp |

The data increment was real (105 new verified items, +21 % of the demonstration count) and the
correction distribution was targeted (t6 29, t9 23, t8 20 of 105). The failure is in the conversion
step, not in the data generation.

---

## 6. Final held-out result (PRO-600)

The policy after rollback is pi_0 (OFT-Long K=16), evaluated on the *same* 600 PRO episodes as the
Phase A baseline (paired by suite/task/state), K=16, same seeds.

| suite | Phase-A base (K=1) | final pi_0 (OFT-Long, K=16) | paired delta | b/c | exact McNemar p |
|---|---|---|---|---|---|
| libero_10_lan | 62/150 = 41.33 % | 102/150 = 68.00 % | **+26.67 pp** | 53/13 | 2.4e-06 |
| libero_10_object | 41/150 = 27.33 % | 59/150 = 39.33 % | **+12.00 pp** | 33/15 | 0.0051 |
| libero_10_swap | 0/150 = 0.00 % | 0/150 = 0.00 % | 0.00 pp | 0/0 | 1.00 |
| libero_10_task | 3/150 = 2.00 % | 10/150 = 6.67 % | +4.67 pp | 9/2 | 0.065 |
| **all** | **106/600 = 17.67 %** | **171/600 = 28.50 %** | **+10.83 pp** | **93/28** | **2.4e-09** |

Paired bootstrap 95 % CI for the overall difference: **[+7.33, +14.33] pp**. The +3.0 pp target with
paired p < 0.05 is met with room to spare — **by pi_0, the starting policy, not by an accepted
update.** Every candidate the loop produced was rejected, so this number measures what the K=16 OFT
recipe transfers to the PRO perturbations, and it is the honest ceiling the RSI loop failed to move.
(Note the comparison is also a decode comparison: K=1 base vs K=16 chunked policy. A same-decode
control would need the base model at K=1 vs an OFT policy at K=1; that control was not run and the
+10.83 pp must not be attributed to the recipe alone.)

---

## 7. Deviations, incidents, and what was killed

1. **600-episode PRO protocol is 15 states/task, not 50** (budget); four HF perturbation suites, not
   the runtime `env` suite; the 49.5 % published baseline does not reproduce (17.67 %).
2. **Guard replaced after measurement** (Spatial 0/250) by the Long 40-44 / 45-49 split; declared in
   AMENDMENT3 before round 1.
3. **pi_0 is the 3,000-step endpoint** (2k-equivalent by the established bit-identical result).
4. **Retrain recipe deviates from AMENDMENT1**: 1000 steps -> 400/300/100 because 1,000 steps at the
   recipe's LR destroyed the policy; the deviation is reported, not hidden.
5. **The unauthorised `/data2/cjtest_beat/rsi/` e0 effort was killed** on the parent's instruction
   (PIDs in `logs/KILLED_E0.txt`); it was competing for cards. Nothing else was touched.
6. **One swap-shard restart**: the PRO `libero_10_object` shard first died on a missing
   `yellow_stove` fixture (PRO object classes/assets ported additively from the PRO fork); the swap
   shard was restarted once and its tail split across four GPUs; final denominator is exactly 600
   with per-episode dedup by (suite, task, state).
7. Every launcher exported `OMP/MKL/OPENBLAS/NUMEXPR_NUM_THREADS=6`; GPUs 4-7 only; all PIDs recorded
   under `pids/`; no pattern kills.

---

## 8. Files

`PREREGISTRATION.md`, `AMENDMENT1.md` (ascent), `AMENDMENT2.md` (fast-loop threshold), `AMENDMENT3.md`
(working guard + real-RSI coupling), `code/` (harness copy, RSI engine, stats), `logs/phaseA/` (600
episodes), `runs/practice_r1/` (round 1 episodes, triggers, corrections), `ckpt/pi0`, `ckpt/round_1*`,
`ckpt/retry*`, `res/decision_*.json`, `res/panels_*`, `res/eval_final/`, `res/FINAL_STATS.json`.