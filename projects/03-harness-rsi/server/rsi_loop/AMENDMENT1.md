# AMENDMENT 1 — ascent objective (written before any Phase B rollout)

**Timestamp** 2026-10-25T08:20Z. **Status** Phase A still running (no Phase B episode exists yet);
this amendment is therefore written before any result it governs. PREREGISTRATION.md remains the
record of Phase A and of the equipment; this file supersedes §2.6-2.8 of it where they conflict.

## Reason

The parent agent's measured fact: K=16 reaches 82.0% on LIBERO-Long at a **2,000-step** budget and is
bit-identical at 5,000 steps (8/8 discordant, p=1.00) — 2,000 steps is 0.51 epochs, so the policy has
not even seen the 500 demonstrations once. K=8 needed 25,000 steps (6.4 epochs) for 80%. The 82%
level is therefore a **data ceiling, not a capacity or optimisation ceiling**. The objective is no
longer "is RSI supported?" (a verdict); it is **ascent**: push success rate as high as it will go
over rounds, with the rise over rounds as the paper's claim. The kill criteria still apply.

## The amended loop

1. **Base configuration pi_0**: OFT LoRA r=32 + K=16 chunk head trained from
   `openvla-7b-finetuned-libero-10` on the 500 LIBERO-Long demonstrations for **3,000 steps**
   (the run in progress; the established 2k-vs-5k comparison says the 3k endpoint is
   performance-identical to the 2k one; declared because the checkpoint is only written at segment
   end).
2. **Each round r = 1,2,3...**
   a. **Data generation**: 200 on-policy Long episodes (tasks 0-9 x states 40-49), K=16, trigger
      every 4th chunk boundary, M=4 corrective chunks, strict matched-contrastive admission
      (own continuation fails AND >= margin correctives succeed). Admitted corrections accumulate.
   b. **Retrain from the same pi_0**, not from the previous round: 2,000 AdamW steps, batch 32,
      80% admitted corrections / 20% demonstration anchor, lr_lora 2e-4 / lr_head 1e-3, cosine,
      seed 7. Each round is therefore a pure *data-scaling* experiment: same init, same compute,
      more self-generated data.
   c. **Dev slice**: LIBERO-Long tasks 0-9 x states 40-49 = **100 episodes**, paired by
      (task, state), reported every round with Wilson CI and a paired bootstrap CI. This curve is
      the paper figure. The round's checkpoint is the one with the higher dev success rate
      (ties -> earlier round).
   d. **Guard (safety filter, not a claim)**: LIBERO-Spatial tasks 0-4 x states 0-49 = 250 episodes,
      candidate vs the current best. If the guard shows a *significant negative* effect
      (paired delta < 0 and exact McNemar p < 0.10), the candidate is vetoed even if dev improved;
      otherwise the dev decision stands. The guard's delta and p are reported every round.
   e. **Fast loop**: unchanged (trigger stride, admission margin, execution-horizon schedule
      updated every 20 episodes from the running acceptance statistics; no weight change).
3. **Stop rules**: (i) strict admission < 1% over round 1 -> stop, no fuel; (ii) two consecutive
   rounds flat or negative on the dev slice *while cumulative data is still increasing* -> stop,
   corrections exhausted; (iii) otherwise run at least 3 rounds and stop when the dev curve stops
   rising.
4. **Final claim**: the best-dev checkpoint is evaluated once on the untouched **PRO-600** Phase-A
   suite, paired against the Phase-A base rate. Target +3.0 pp, paired, p < 0.05; otherwise honest
   null. A per-round PRO-600 evaluation is *not* required and is not used for selection (the clean
   suite is touched only for the final claim).

## Data accounting (reported every round)

corrections added this round; cumulative corrections; corrections as a fraction of the 500
demonstration trajectories and of the 55,981 training frames; dev gain per 100 new corrections.
Decay of gain per new item is a result, not a failure.

## What does not change

Phase A protocol and suite; the strict admission rule (validity-only 91% vs strict rate is still a
reported result); the harness and its seed formula; the guard panel definition; the requirement that
every arm run is reported with paired CIs.