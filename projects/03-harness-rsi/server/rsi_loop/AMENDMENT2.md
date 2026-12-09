# AMENDMENT 2 — fast-loop tighten threshold, written before round 1

**Timestamp** 2026-10-25T09:55Z. No Phase B practice round has run yet; the only admission data in
existence is the 2-episode pipeline smoke (episode 41: 2 admissions / 10 verified triggers = 20%).
This amendment is therefore written before any round result.

## Change

The fast-loop rule in AMENDMENT1 §2e tightened the harness parameters when the strict admission rate
exceeded **5%** (stride 4 -> 8, margin 1 -> 2). With the ascent objective, corrections are the fuel
and the binding constraint, and the pipeline smoke already shows a strict rate near **20%**. Tightening
at 5% would halve the trigger count and double the admission threshold for most of round 1 — the one
round whose entire purpose is to produce the first self-generated data increment.

The tighten threshold is therefore **25%**:

* strict admission < 1% -> loosen: `stride = max(2, stride/2)`, `margin = 1`;
* strict admission > 25% -> tighten: `stride = min(8, 2*stride)`, `margin = 2`;
* otherwise unchanged.

The 25% choice is a quality judgement made before seeing a round: above that rate the correction
distribution is likely to be dominated by near-duplicates of the greedy chunk, so tightening (fewer
triggers, stricter margin) is the right trade. The execution-horizon rule is unchanged.

## Round sizing

Round 1 uses **200 stratified episodes** (allocation proportional to per-task `1 - dev SR`, floor 10,
from the pi_0 dev table: 66/100 = 66.0%). If the dev curve rises, rounds 2 and 3 use 150 episodes
each to keep the wall-clock inside the session; the allocation is recomputed from the current
policy's dev table every round. The round table reports the allocation and what each round cost.