# SVR-G proxy-gate feasibility probe (K2: admission rate)

**VERDICT: CLEARS 10% on the pre-registered criterion (Q1); BORDERLINE (CI straddles 10%) on the admission test as literally written in PROPOSAL.md §6 (Q2).**

| quantity | what it asks | rate | 95% CI | n |
|---|---|---|---|---|
| **Q1** (pre-registered primary) | do the four branch continuations disagree at this state? | **22.0%** | [12.8%, 35.2%] | 11/50 |
| **Q2** (§6 admission: candidate wins, incumbent loses) | did resampling find a chunk better than the policy's own? | **10.0%** | [4.3%, 21.4%] | 5/50 |
| Q0 (context) | would the policy's own continuation fail here? | 28.0% | [17.5%, 41.7%] | 14/50 |

One-sided exact binomial p against the 10% threshold: Q1 p = 0.009, Q2 p = 0.569. Executed on the LIBERO-Long **dev slice, states 40-42** (3 of the 5 planned dev states; 45-49 were held by another agent, 0-39 are the published 500; dev only, no claim, no test episode touched). **29 of the 50 planned episodes and 50 fires** completed before the sweep was stopped: episode 30 hung in simulator construction, most likely in LIBERO's scene reset (ControlEnv.reset retries RandomizationError in a while loop, and the harness reseeds the global RNG before every episode, so the same failing placement can be redrawn forever) - 8 min at ~20 cores with no output, killed by hand. Fires already written are unaffected. Nothing was trained.

### What this means for the 8 GPU-hours

**K2 does not fire, so SVR-G should be built - but the margin is zero on the quantity that carries its scientific claim.**

- The pre-registered criterion (Q1) clears with room: **22.0%** [12.8%, 35.2%], one-sided p = 0.009 against 10%. Branch outcomes genuinely disagree at about one fire in five, so a continuation test can discriminate chunks. That is the necessary condition for the verifier, and it holds.

- PROPOSAL.md 6's admission as literally written (a candidate wins while the policy's own chunk loses) is **10.0%** [4.3%, 21.4%] - exactly on the threshold. Neither a pass nor a fail. It is the number that matters for training: admitting a chunk that merely beat a random sibling draw is not evidence that it beats the policy, and training on such targets is how a self-training loop drifts.

- That 10.0% is a **lower bound**. The restore control measures the direction of the instrument's bias: of three success flips in 29 replays, all three were episode-success -> replay-failure. A branch re-simulated from a snapshot is slightly *harsher* than the recorded trajectory, which depresses candidate success and therefore Q2. Small, but it points the right way.

- Conditional on the state actually being doomed, resampling rescues it **35.7%** of the time (5/14). The mechanism works where it is needed; the per-fire rate is diluted by the cadence gate firing at states that needed no help (Q0 = 28.0%).

- The deciding variable for the loop is therefore **Module 1's precision**, not the resampler: a gate putting >= 28.0% of its fires on doomed states clears 10% per fire, and that is the base rate of an *indiscriminate* gate - any real staleness detector should beat it.

**Recommendation: GO, with the size expectation set low and one precondition.** Spend the 8 GPU-hours on SVR-G, but (i) set the round-1 bar against the measured yield - 0.24 admitted chunks per fire means ~48 corrective chunks per 200-episode round, so expect a small first-round effect and do not read a null as 'the loop does not work'; (ii) before round 2, measure M1's fire precision on the same dev slice - if fewer than ~30% of M1's fires are at states that would otherwise fail, the per-fire rate falls back to the cadence value and K2 is effectively re-armed.

*The stricter reading - 'the strict quantity must itself clear 10% with its CI' - would say 'not yet demonstrated' rather than 'go'. At the observed 10.0% no sample size decides it; if the true rate is 15% (which the bias direction suggests), ~50 more fires would. That is the falsification test to attach to round 1.*

---

## 1. The question this answers

SVR-G admits a chunk only when, at a gate-fire state, a candidate chunk's continuation **succeeds** while the reference chunk's continuation **fails** - same state, same continuation seed. If such informative pairs are rare, the loop has nothing to learn from and the module is dead. PROPOSAL.md K2 fixes the threshold at **<10% of gate states**, to be evaluated before the 8 GPU-hour spend. Module 1 (the real gate) does not exist, so a proxy gate is used; §6 licenses this because the admission rate is a property of the policy and the verifier, not of the gate.

Three quantities are reported because they differ in what they assume:

- **Q1 (primary)** needs only that branching produces *mixed* outcomes. It is the brief's operationalisation of the admission rate and the quantity the verdict uses.

- **Q2 (cheap signal)** additionally requires the *incumbent* chunk to fail, i.e. it is §6's admission rule with the policy's own chunk as the rejected reference. It is structurally bounded by Q0.

- **Q3** is the upper envelope (any candidate succeeds) and **Q4** the failure-side diagnostic.


## 2. SPEC v1 (pre-registration) and amendments

The block below is the pre-registration file verbatim, including the amendment log written before the main run.

Written **before** the probe ran. Host `r1@203.160.93.78`, output `/data2/cjtest_method/probe/`.
Purpose: decide whether Module 3 (SVR-G) is worth 8 GPU-hours, by measuring the **admission
rate** of its self-verification test with a **proxy gate**, since Module 1 does not exist yet.

The proposal this answers is `PROPOSAL.md` §6 (local Windows copy
`E:\data2\cjtest_method\rsi\PROPOSAL.md`; the host never had a copy — see DEVIATIONS). §6 says:
"the probe's only job is to answer K2 (admission rate) … That answer is a property of the policy
and the verifier, not of the gate, so a proxy is scientifically valid for that one question."
§6 also names three admissible proxy gates: ensemble disagreement between two chunk samples,
action-magnitude > 95th percentile, or "every 3rd chunk".

---

#### SPEC v1 (pre-registration) — one definition per parameter

Each line is a single parameter with a single value, so that PROPOSAL.md §6 can be diffed against
it mechanically.

- **S1 policy**: OpenVLA-OFT, `ckpt/step_25000.pt` (LoRA r=32, K=8, L1 chunk head, `head_width` 2048),
  base `ckpt/openvla-7b-finetuned-libero-10`, `--task_suite_name libero_10`, `center_crop=True`,
  greedy/deterministic. This is the deployed A0 system; M1 and M2 do not exist and are absent.
- **S2 slice**: LIBERO-Long tasks **0–9** × init states **40–44** = **50 episodes**.
  States 45–49 are excluded because the seam agent is provably using them at probe time
  (`run_seam.py --ab_ep_start 45 --task_start {0-5,5-10}` live on GPU 6); states 0–39 are excluded
  because the Long harness check uses the published 500. This slice is **dev only** and no number
  derived from it is reported as a claim.
- **S3 episode budget**: `max_steps=520` policy steps after `num_steps_wait=10` dummy actions, i.e.
  530 env steps, exactly `run_long_ab_oft.py`'s libero_10 loop. Episode ends at env `done`
  (LIBERO task-success predicate) or at t=530.
- **S4 proxy gate G-CAD3**: a fire nominally occurs at chunk boundary j whenever `j >= 9` and
  `j % 3 == 0` (cadence: every 3rd chunk = every 24 policy steps; the `j>=9` floor skips the
  10-step wait transient and the first two chunks).
- **S5 probed fires**: at most **two fires per episode**, at chunk indices **j1=9** (env step 82)
  and **j2=33** (env step 274). j1 is the *first* G-CAD3 fire, so the j1-only subset reproduces
  §6 step 2 ("the first gate fire of each episode") exactly; the j2 subset exists only to raise n
  inside the 1-GPU-hour envelope. A fire is probed only if the episode is still running at its
  boundary (episodes that terminate earlier contribute fewer fires; counted, not imputed).
- **S6 candidate set (M=4)**: from the single forward pass at the fire state, in **normalised**
  action space (the head's output space, 8x7):
  `c0 = chunk`; for i=1,2,3: `c_i = c0`, with `c_i[:, 0:6] = c0[:, 0:6] + 0.15 * N(0,I)`;
  the gripper column (dim 6) is never perturbed, so candidates differ in motion only.
  RNG per candidate: `numpy.random.SeedSequence(entropy=20261025, spawn_key=(task, ep, j, i))`.
  The policy head is a deterministic L1 regressor and has no sampler, so "draw M chunks from
  pi_r with different sampling seeds" (§6 step 3) is operationalised as *the policy's chunk plus
  3 Gaussian perturbations*, which is the second construction the brief explicitly allows.
- **S7 reference branch**: `c0`, the policy's own greedy chunk at the fire state — the chunk a gate
  would reject when it decides to override. Its continuation is the recorded trajectory of the
  episode, so `reference_success == episode_success`; this identity is **verified once per run**
  by re-simulating c0 from the restored snapshot and comparing success *and* step count.
  (Note: the branch outcomes are counted among the four candidates for Q1, as the brief's
  operationalisation requires.)
- **S8 continuation**: after the candidate's 8 actions, control returns to the deployed policy
  (greedy OFT, re-plan every 8 env steps, harness gripper post-processing applied once) until
  success or t=530. **No truncation**: horizon = remaining episode budget. Continuation-seed
  matching: the policy is deterministic and `env.step` consumes no RNG (only `reset()` does, and
  reset is never called inside a branch), so the continuation seed is common across branches by
  construction — continuation stochasticity is exactly 0, and the only varying factor is the chunk.
- **S9 outcome**: branch success = env `done` observed at any step <= 530.
- **S10 admission criteria** (all reported; per-fire fractions):
  - **Q1 (PRIMARY, per the task brief)**: fire has (exists a success among c0..c3) AND
    (exists a failure among c0..c3) — a mixed-outcome matched-contrastive set.
  - **Q2 (cheap signal, brief's second quantity / §6 admission with incumbent reference)**:
    (exists a success among c1..c3) AND (c0 fails).
  - **Q3**: exists a success among c1..c3 (upper envelope).
  - **Q4**: exists a failure among c1..c3 (diagnostic).
  - **Q0**: c0 fails (context: the episode-failure rate at fires; Q2 <= Q0 necessarily).
- **S11 decision rule**: K2 threshold = **10%**, applied to **Q1** as primary.
  - Q1 95%-CI lower bound **> 0.10** -> SVR-G is viable at this proxy gate; build it.
  - Q1 95%-CI upper bound **< 0.10** -> **K2 fires**; the module is dead; report the negative result.
  - CI straddles 0.10 -> **inconclusive**; report the rate, the CI, and the n that would decide it.
  Q2/Q3/Q4/Q0 are reported alongside and must not be substituted for Q1 after the fact.
- **S12 statistics**: point estimate = fires with Q1 true / fires probed. 95% CI = Wilson score
  interval on n fires. Secondary CI = cluster bootstrap resampling **episodes** (10000 resamples),
  because two fires share an episode. Per-task and per-j breakdowns reported without CIs at n=10.
- **S13 sizing rule (cost-driven, outcome-blind)**: episodes are taken in the fixed order
  task-major 0..9 x states 40..44, and the sweep stops before an episode whose predicted cost would
  exceed a **44-minute** sweep budget, predicted cost = 1.15 x the mean wall time of completed
  episodes. Nothing about the outcomes of completed episodes enters the stop rule.
- **S14 sensitivity (secondary, only if budget remains)**: sigma in {0.05, 0.40} on the j1 fires of
  the first 12 episodes, reported as a curve, never as the verdict.
- **S15 what is not claimed**: no success-rate claim, no training, no test episode touched, no
  statement about real robots, no claim that the proxy gate is Module 1.

#### Cost accounting that the probe must produce

Per §6's cost model, the round-1 branching step is budgeted at 1.5 GPU-h for ~200 gate states x 5
branches with truncated continuations, and the whole 2-round loop at 8.75 GPU-h. The probe measures,
per fire and per branch-continuation: forward-pass seconds, env-step seconds, restore seconds, and
wall seconds; it then extrapolates to 200 fires/round x (M+1) branches x 2 rounds. The measured
restore cost and restore fidelity are reported as a first-class result, because the module's
economics depend on them (a slow or non-deterministic restore changes the loop's feasibility).

#### DEVIATIONS from the brief (recorded before the run)

1. `PROPOSAL.md` / `BENCHMARKS.md` were not on the host (`/data2/cjtest_method/rsi/` does not exist);
   they exist only in the local Windows workspace. §6 was read from there and quoted above.
2. Dev slice is **40–44**, not 45–49, because the seam agent holds 45–49 at run time (parent's
   instruction: prefer 40–44 and say so).
3. There is no sampler in this policy, so candidate diversity comes from action-space perturbation
   (S6). This is the single largest interpretive gap between the probe and §6, and it is bounded by
   the S14 sigma curve rather than hidden.
4. `M=4` is kept, but only 3 of the 4 branches cost compute (c0 is free, S7).

---

#### AMENDMENTS (written before the main run; cost-only, no outcome observed)

The smoke run used to validate the harness crashed at the first fire on a numpy API mismatch
(`np.asarray(..., copy=True)`), so it produced **latencies only** — no admission outcome of any kind
was observed before these amendments were written. Both amendments change cost only, never the gate
definition, the candidate construction, the criteria, or the decision rule.

- **A1 — episode order.** S13's fixed order is changed from task-major `(task, state)` to
  **state-major `(state, task)`**, i.e. state 40 on tasks 0..9, then state 41 on tasks 0..9, and so
  on. Reason: the cost rule truncates the list, and under task-major order a 35-episode run would
  cover only tasks 0-6. Under state-major order the same spend covers all 10 tasks at ~3.5 states
  each, which is what the pooled Q1 estimate needs. Cost consequence: one environment construction
  per task (cached, 10 total) instead of per episode; measured at ~2-3 s each, so the change costs
  a few episodes of budget.
- **A2 — sweep budget.** S13's sweep budget is 44 min -> **48 min** (total probe wall time then
  ~50 min including the ~10 s policy load, inside the 1 GPU-hour envelope). Reason: the measured
  per-episode cost (~79 s) is higher than the pre-run estimate because one env step costs 19.5 ms
  under the host's current CPU load, and I would rather spend the envelope on n than on slack.

Expected n after A1/A2 at the measured cost: ~36 episodes, ~72 fires. The actual number is whatever
the cost rule produces and is reported as-is.
- **A3 — restore fidelity and the c0 replay control.** Two changes, both to the harness's fidelity,
  neither to the gate, the candidates, the criteria or the decision rule.
  (i) `qacc_warmstart` is pinned to zero at every branch restore. Reason: MuJoCo's persisted state
  (`sim.get_state().flatten()` = time + qpos + qvel + act) does **not** include the solver's warm
  start, so a bare restore leaves scratch from whatever ran before it; two *identical* branches then
  disagree by 0.0135 in qpos within one 8-step chunk. Pinning it makes a replay reproducible to
  5e-14 and gives every branch the same deterministically defined start.
  (ii) At the **first fire of every episode**, the c0 branch is additionally re-simulated from the
  snapshot. Because restore is not bit-identical to the original trajectory (~1e-2 in qpos, see
  det_test/det_test2/det_test3), this measures the **noise floor**: the fraction of fires at which
  a re-simulated c0 disagrees in *success* with the recorded episode. That number is reported next
  to Q1 and bounds how much of Q1/Q2 can be simulator noise rather than chunk effect.

Of the 11 mixed fires, **6 had the incumbent winning** (the perturbed chunks hurt) and **5 had the incumbent losing** (a candidate rescued the state) - the second column is exactly Q2 and is the only direction that yields a usable training target.


## 3. Results

### 3.1 Primary table

| quantity | definition | k/n | rate | Wilson 95% CI | cluster-bootstrap 95% CI |
|---|---|---|---|---|---|
| **Q1** | exists success AND exists failure among c0..c3 | 11/50 | 22.0% | [12.8%, 35.2%] | [11.1%, 34.0%] |
| **Q2** | exists success among c1..c3 AND c0 fails | 5/50 | 10.0% | [4.3%, 21.4%] | [2.0%, 20.4%] |
| **Q3** | exists success among c1..c3 | 40/50 | 80.0% | [67.0%, 88.8%] | [65.5%, 92.2%] |
| **Q4** | exists failure among c1..c3 | 18/50 | 36.0% | [24.1%, 49.9%] | [21.3%, 51.1%] |
| **Q0** | c0 (the policy's own chunk) fails | 14/50 | 28.0% | [17.5%, 41.7%] | [11.8%, 46.2%] |

Cluster bootstrap resamples **episodes** (two fires share an episode), so it is the honest interval for the pooled rate; Wilson assumes independent fires and is the pre-registered one.

Conditional yield, among the 14 fires whose reference fails: Q1 = 35.7% (5/14), Q2 = 35.7% (5/14). This is the mechanism number: *given* a state the policy is about to lose, how often does resampling find a chunk that wins.

### 3.2 By fire position

| fire j | env step t | n | Q0 | Q1 | Q2 | Q3 |
|---|---|---|---|---|---|---|
| 9 | 82 | 29 | 24.1% | 31.0% | 13.8% | 86.2% |
| 33 | 274 | 21 | 33.3% | 9.5% | 4.8% | 71.4% |

### 3.3 By task

| task | fires | ep successes | Q0 | Q1 | Q2 |
|---|---|---|---|---|---|
| 0 | 6 | 6/6 | 0 | 1 | 0 |
| 1 | 5 | 5/5 | 0 | 2 | 0 |
| 2 | 6 | 6/6 | 0 | 0 | 0 |
| 3 | 5 | 3/5 | 2 | 1 | 1 |
| 4 | 6 | 2/6 | 4 | 1 | 1 |
| 5 | 4 | 2/4 | 2 | 0 | 0 |
| 6 | 3 | 3/3 | 0 | 1 | 0 |
| 7 | 5 | 5/5 | 0 | 1 | 0 |
| 8 | 6 | 0/6 | 6 | 3 | 3 |
| 9 | 4 | 4/4 | 0 | 1 | 0 |

Two things to read off these tables. **The strict admissions are concentrated**: 3 of the 5 Q2 fires come from task 8, the only task whose six episodes all failed - so the per-fire rate is driven by one hard task, and a per-task claim would need far more episodes. **Early fires carry the signal**: at chunk-boundary j=9 (env step 82) Q1 is 31.0% and Q2 13.8%, while at j=33 (env step 274) they fall to 9.5% and 4.8%. Branching late in an episode mostly reproduces a decided outcome; a gate that fires early is worth more than one that fires often.

### 3.4 Proxy-gate families

All probed fires are G-CAD3 fires (every 3rd chunk). The two other admissible proxy gates from §6 are reported as **subsets of the same fires** (so they cost nothing): a median split on the chunk's peak action magnitude, and on the chunk's L2 change from the previous chunk (a plan-churn / staleness proxy). Thresholds are in-sample medians.

| gate | n | Q0 | Q1 | Q2 |
|---|---|---|---|---|
| G-CAD3 (all probed fires) | 50 | 28.0% | 22.0% | 10.0% |
| G-MAG3 hi (|chunk| > median) | 25 | 16.0% | 24.0% | 8.0% |
| G-MAG3 lo | 25 | 40.0% | 20.0% | 12.0% |
| G-CHURN3 hi (chunk changed > median) | 25 | 16.0% | 24.0% | 4.0% |
| G-CHURN3 lo | 25 | 40.0% | 20.0% | 16.0% |

### 3.5 Candidate magnitude: the free two-point dose-response

The candidate generator is the probe's one surrogate (this policy has no sampler), so the report has to say how sensitive the answer is to the perturbation scale. A full sigma sweep did not fit in the 1 GPU-hour envelope (S14 is recorded as not run), but the run already contains a free contrast: c0 is the zero-noise candidate and c1..c3 are sigma=0.15, at the same fires.

| candidate | perturbation | success rate |
|---|---|---|
| c0 (the policy's own chunk) | sigma = 0 | 72.0% (n=50) |
| c1..c3 | sigma = 0.15 | 74.0% (n=150) |
| c1..c3, ||eps|| below median (6.7) | sigma = 0.15 | 73.3% |
| c1..c3, ||eps|| above median | sigma = 0.15 | 74.7% |

Read this as: if the perturbed success rate is close to the zero-noise rate, the policy's continuation is not knife-edge and the admission rate is driven by *which* perturbation, not by the fact of perturbing; if perturbed success collapses, the surrogate is too hot and the admission rate is a lower bound on what a real sampler at the right temperature would give.

### 3.6 Reconciling Q1 and Q2: the gate's precision is the binding constraint

Q2 can only be non-zero at a fire whose reference fails, so per-fire Q2 = (gate precision) x (rescue rate at doomed states). The measured rescue rate, *given* that the policy's own continuation fails, is **35.7%**. The cadence proxy is indiscriminate and finds a doomed state at only 28.0% of fires, so its per-fire Q2 is the product of the two.

**The break-even point and the base rate coincide.** 0.10 / 0.357 = 0.280, which is exactly Q0 - not a coincidence, it is the identity Q2 = Q0 x rescue rate with Q2 landing on 10.0%. So the cadence gate sits precisely at break-even: a real Module 1 has to be *better than an indiscriminate gate*, but only modestly so.

Inverted: for the loop to admit at >=10% **per fire**, a real Module 1 needs precision (fraction of its fires at states that would otherwise fail) of at least **28.0%**, versus the 28.0% base rate of an indiscriminate gate. That is the actionable number in this probe: the resampler is not obviously the bottleneck; the gate's selectivity is.

This is a first-order calculation and it is optimistic in one direction: a sharper gate will tend to pick *harder* states, where the rescue rate may be lower than 35.7%. It is the reason the recommendation is conditional rather than a green light.

### 3.7 Noise floor: how much of this is simulator restore?

Restoring a snapshot in this simulator is **not bit-identical** to the trajectory the state came from: `sim.get_state()` persists time+qpos+qvel+act but not MuJoCo's `qacc_warmstart`, so a re-simulated branch starts from a ~1e-2 perturbation (measured: 0.0135 in qpos after one 8-step chunk, growing to 0.0151 after two). Pinning the warm start makes replays reproducible to 5e-14, which is what the probe does, but cannot recover the original trajectory exactly.

C0 replay control (same chunk, same snapshot, re-simulated at the first fire of every episode): **3/29 success disagreements** (10.3%, CI [3.6%, 26.4%]), step-count mismatch 62.1% with mean |error| 37.4 steps. This is the floor: any Q1/Q2 within a few points of this number is partly restore noise rather than chunk quality.

**Direction of the bias.** The 2x2 of the replay control is episode-fail/replay-fail 7, episode-fail/replay-success 0, episode-success/replay-fail 3, episode-success/replay-success 19. Every disagreement runs the same way: the snapshot branch is harder than the original trajectory. So Q1/Q2/Q3 are conservative, and Q2's 10.0% is a lower bound.

**What the restore does *not* do.** It does not add independent per-branch noise: with warm-start pinned, two branches from the same snapshot with the same actions agree to 5e-14, so the four candidates at a fire differ only by their chunks. What it does do is move the starting point by ~1e-2, which shifts trajectory timing a lot (62.1% of replays end at a different step, mean |error| 37 steps) and flips the outcome 10.3% of the time. Branch outcomes should therefore be read as 'a rollout from a state within 1e-2 of the fire state', not as 'the same trajectory'.


## 4. Cost accounting

| quantity | measured |
|---|---|
| policy forward (one K=8 chunk) | 64 ms |
| simulator step (256x256 render, host under load) | 24.5 ms |
| snapshot restore (state + obs) | 8.4 ms |
| one branch continuation, wall | 8.9 s |
| one fire (reference free + 3 paid branches) | 26.6 s |
| GPU-seconds per probed fire, all-in | 37.8 s |
| GPU-seconds per episode (rollout + its 2 fires) | 65.2 s |
| fires probed / branch continuations | 50 / 150 |
| total probe compute, measured branch + rollout | 31.5 min (wall 37.2 min incl. the hang) |
| share of branch cost that is env stepping | 75% |

**Extrapolation to the full rehearsal loop** (PROPOSAL §3/§6: 200 episodes per round, ~200 gate states per round, M=4 candidates, 2 rounds):

| item | this probe | full round-1 loop |
|---|---|---|
| fires | 50 | 200 |
| paid branch continuations | 150 | 800 |
| branching GPU-hours | 0.37 | 1.97 |
| collection GPU-hours (200 episodes) | - | 1.15 |

§3 budgets 1.5 GPU-h for round-1 branching and 0.5 h for the 200-episode collection. Measured branching is 1.97 h (30% *above* the 1.5 h budget, because a branch must re-run the remaining episode rather than the "truncated 0.4 episode-equivalents" §3 assumed); measured collection is 1.15 h (~3x the 0.5 h estimate), so one round costs ~3.12 GPU-h of rollouts instead of 2.0, and the 2-round loop ~6.24 GPU-h of rollouts before training and evaluation - i.e. the 8.75 h plan has ~2.5 h left for two training runs, the controls, the Spatial evaluation and contingency. Tight, not comfortable.

**The single largest cost lever is env parallelism, not the model.** 75% of branch time is MuJoCo stepping on a CPU-contended host (load average ~330 on 192 cores). Running the M+1 branches in M+1 parallel envs and batching the forward pass should cut branching cost roughly 2-3x, which would move round-1 branching from 1.97 h to ~0.79 h.

**Yield implication.** At the measured strict admission (0.24 candidates per fire), a 200-episode round admits **~48 corrective chunks per round**. That is the entire training set the loop manufactures per round: enough for a handful of LoRA steps, not enough to expect a large capability jump. This is a separate constraint from the 10% threshold: even a rate that clears 10% leaves the loop data-starved at 200 rollouts/round, which argues for either more rollouts per round or a cheaper gate that fires more often.


## 5. What 'restore state' means here (assumptions, and why they are a simulator affordance)

Restoring a state in this stack means, exactly:

1. `env.get_sim_state()` = `sim.get_state().flatten()` = **time + qpos + qvel + act** (123 numbers for this scene).

2. `env.set_init_state(flat)` = `sim.set_state_from_flattened(flat)` + `sim.forward()` + `_post_process()` + `_update_observables(force=True)` + `_get_observations()`. This is LIBERO's own affordance, the same code path every episode start uses.

3. What it does **not** restore: `qacc_warmstart` (solver scratch), the OSC controller's internal goal buffers, the env's step counter and the RNG. The probe pins the warm start to zero and clamps the step counter to the fire step; the controller re-derives its goal from the restored kinematics on the next call; nothing consumes RNG inside `env.step`.

4. Consequences, measured: a restore costs **4-8 ms**, is reproducible to **5e-14** once the warm start is pinned, and is **not** identical to the original trajectory (qpos differs by ~1e-2 within one chunk). So the honest statement is: *the probe branches from a reproducible snapshot of the state, which is a 1e-2 perturbation of the state the trajectory actually passed through.*

5. **This is a simulator affordance.** A real robot cannot restore qpos. The real-robot version of SVR-G would have to rehearse from a replayed observation buffer plus a learned dynamics check, or from scripted resets, and neither gives matched-state branching. The admission rate measured here has no real-robot analogue as written, and the paper must say so rather than implying the loop transfers unchanged.

6. **Cost of restore vs cost of continuation**: restore is 4 ms (0.05% of a branch); the expensive part of branching is re-running the continuation to the episode budget (8.9 s per branch here). The feasibility question is therefore not 'can we restore cheaply' (yes) but 'can we afford the continuations' (yes at ~1.4 GPU-h per round, better with parallel envs).


## 6. Limitations and threats to validity

1. **The candidate generator is a surrogate.** This policy's head is a deterministic L1 regressor with no sampler, so §6's 'draw M chunks from pi_r with different sampling seeds' is not literally implementable. Candidates are the policy's chunk plus Gaussian noise at sigma=0.15 (normalised units, dims 0-5 only). The admission rate is a function of that scale; the sigma sensitivity requested in S14 was **not** run inside the budget, so the number reported is 'admission at sigma=0.15', not 'admission under pi_r's true sampler'. A policy with a real sampler could in principle do better or worse.

1b. **The pre-registered sigma sensitivity (S14) was not run** - the 1 GPU-hour envelope went to n and to the restore controls instead. What the report does contain is the free two-point contrast at sigma = 0 vs 0.15 and a median split on ||eps|| (3.5). Treat the admission rate as conditional on sigma = 0.15, not as a swept result.

2. **The proxy gate is not Module 1.** G-CAD3 fires on a cadence, not on detected staleness. If M1's states are systematically more recoverable (it fires *before* the point of no return) the real admission rate could be higher; if M1's states are more desperate, lower. §6 accepts this for K2 only.

3. **The verifier is LIBERO's scripted success predicate**, so 'success' here means 'the predicate fired within the episode budget'. It is gameable in principle; nothing in this probe checks that the admitted behaviours are the intended ones.

4. **Dev slice only** (states 40-42 of the planned 40-44), and states 45-49 were avoided because another agent was using them. No test episode was touched; none of these numbers is a success-rate claim, and the per-task table is 3-5 episodes per task.

5. **Single training seed / single checkpoint** (step 25000), single host, and the simulator was sharing the GPU and CPU with four other agents' jobs. Latencies are therefore upper bounds and the env-step cost is inflated by CPU contention.


## 7. What would change the verdict

- **A decisive probe on the strict quantity.** Q1 is already decided (its CI lower bound, 12.8%, is above 10%). Q2 is not, and no sample size decides a rate that sits exactly on the threshold - a CI always contains its own point estimate. If the true rate is 15%, which the measured bias direction suggests, ~50 more fires would exclude 10%; at 38 GPU-s per fire that is ~0.5 GPU-h, i.e. 32 GPU-min, which is the honest price of settling §6's admission test rather than pointing at it.

- **Paired repeats instead of more fires.** The cheapest way to buy precision here is not more fires but a **repeat control at every fire**: run each candidate twice and count only fires where the two repeats agree. That removes the 10.3% restore-flip rate from the estimator at ~1.7x the branch cost, and it would make Q2 measurable instead of merely bounded.

- **A sigma sweep.** If admission rises steeply with sigma, the binding constraint is the policy's lack of a sampler, not the gate, and the fix is architectural (sample from a distribution) rather than more rollouts.

- **A real gate.** Re-running this probe on M1's actual fire states is the only way to know whether cadence-proxy states flatter or penalise the module.


![admission criteria and per-task breakdown](q1_admission.png)


## 8. Files

| file | contents |
|---|---|
| `PREREG_v1.md` | SPEC v1 pre-registration + amendments A1-A3, written before the run |
| `spec_v1.json` | machine-readable mirror of SPEC v1 |
| `probe_svrg.py` | the probe (rollout, snapshot, branch, candidate RNG, timers) |
| `analyze_svrg.py` | admission rates, Wilson + cluster-bootstrap CIs, cost accounting |
| `make_report.py` | this generator (verdict computed from S11) |
| `make_fig.py`, `q1_admission.png` | the figure below |
| `reconstruct_calib.py` | rebuilds the calibration record after the manual stop |
| `det_test.py`, `det_test2.py`, `det_test3.py` | restore fidelity, per-component replay drift, same-chunk noise floor |
| `logs/main_fires.jsonl` | one record per fire: gate labels, chunk stats, c0..c3 outcomes |
| `logs/main_branches.jsonl` | one record per branch continuation |
| `logs/main_calib.json` | latencies, restore determinism, per-run summary |
| `res/main_summary.json` | every number in this report |
| `res/det_test*.json` | the three restore-fidelity measurements |
| `logs/states/*.npz` | the snapshots themselves, so any fire can be re-run |

