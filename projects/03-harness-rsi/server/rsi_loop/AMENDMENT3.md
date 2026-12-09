# AMENDMENT 3 — working guard, real-RSI coupling, and round 1 sizing

**Timestamp** 2026-10-25T12:15Z, written before the first practice round of the loop.

## 1. The Spatial guard is retired (measured floor effect)

The pre-registered guard panel was LIBERO-Spatial tasks 0-4 x 50 states. It was measured on pi_0
before round 1: **0 / 250**. Both arms of any comparison would sit at the floor, so the panel cannot
accept or reject anything. It is recorded as measured and retired, not silently dropped.

**Replacement (in-distribution, strictly disjoint):**

| panel | episodes | role |
|---|---|---|
| LIBERO-Long tasks 0-9 x **states 40-44** | 50 | **guard** — weight update accepted/rolled back here |
| LIBERO-Long tasks 0-9 x **states 45-49** | 50 | **reporting** — the ascent curve, never used for a decision |

Decision rule unchanged in form: accept iff the guard paired point estimate is positive AND exact
McNemar p < 0.10; otherwise roll back to the incumbent. The reporting panel is reported every round
with Wilson and paired-bootstrap CIs.

## 2. Real RSI: the policy proposes its own next practice distribution

Each round the current policy's **own** guard+reporting outcomes are analysed and emitted as a
concrete artifact, `runs/proposal_r<round>.json`, containing task weights, the state pool, the
corrective perturbation scale, the next episode count, and a written rationale that quotes its own
per-task and per-state failure counts. Round r+1 collects practice data under **pi_r's proposal**
(not a hand-set stratification and not the previous round's distribution). The analyzer is fixed;
what changes round to round is the failure evidence it sees, i.e. the improver's model of its own
weaknesses.

**The RSI test is gain per 100 new corrections, round by round:**

* flat or rising -> the improver improved -> RSI;
* decaying -> self-training with diminishing returns -> SI only.

This is reported together with the provenance of the corrections (per-task and per-state counts).

## 3. Round sizing and trigger stride

The fast loop's initial trigger stride is **8** (not 4): the round is 400 episodes and the branch
verification cost is ~5.5 s per continuation, so stride 4 would cost ~2.5 h per round. Stride is a
pre-registered fast-loop parameter; the loop lowers it to 4 automatically if strict admission < 1%.
Round 1 = 400 episodes; rounds 2-3 = 300 episodes if wall clock requires, 400 if not.

## 4. Housekeeping

The unauthorised `/data2/cjtest_beat/rsi/` e0 effort (chain_rounds.sh, driver_e0.sh, curve_runner.sh,
e0_pipeline.sh, three watchdogs, train_e0.py + 6 loader workers) was killed on the parent's
instruction; it was competing for cards. All PIDs are recorded in `logs/KILLED_E0.txt`.

Phase A's 600-episode PRO denominator was completed before this amendment.