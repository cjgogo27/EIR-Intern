---

## 4. Step 4 — what the design must change so that both contributions are demonstrable

### 4.1 The arithmetic that constrains every option

The structural finding is not "n=60 is too small". It is that the **certifiability window**

&nbsp;&nbsp;&nbsp;&nbsp;`W(n, p_d) = [ MDE80(n, p_d) , p_d ]`

is empty when the candidate is too similar to its parent, because the largest paired effect a
candidate can express is its own discordance `p_d` (all discordant episodes flipping in its favour).
Recomputed from `code/power_long.py` (the same function every candidate used):

| p_d | n=60: MDE80 | max = p_d | window | n=200: MDE80 | window | n=500: MDE80 | window |
|---|---|---|---|---|---|---|---|
| 0.06 | unattainable | 6.0 pp | **∅** | 4.89 | 1.1 pp | 3.18 | 2.8 pp |
| 0.10 | unattainable | 10.0 pp | **∅** | 6.40 | 3.6 pp | 4.07 | 5.9 pp |
| 0.133 | 13.07 | 13.3 pp | 0.2 pp | 7.47 | 5.8 pp | 4.69 | 8.6 pp |
| 0.15 | 13.88 | 15.0 pp | 1.1 pp | 7.94 | 7.1 pp | 4.99 | 10.0 pp |
| 0.20 | 16.21 | 20.0 pp | 3.8 pp | 9.12 | 10.9 pp | 5.74 | 14.3 pp |
| 0.384 | 22.94 | 38.4 pp | 15.5 pp | 12.60 | 25.8 pp | 7.91 | 30.5 pp |

Three consequences drive the redesign:

1. **At n=60 a champion-like mutation (p_d ≤ 0.117) cannot be promoted at any effect size.** The
   sweep's crop/clip/wait/re-anchor/polish candidates lived exactly there (p_d 0.06–0.28). Their
   null result was *pre-ordained by the proposal distribution*, not by the gate.
2. **The window opens as n grows, but only for candidates with non-trivial p_d.** At n=500 a
   p_d=0.10 candidate can certify down to 4.07 pp; at p_d=0.06 the window is still only 2.8 pp wide.
3. **Therefore the decision must move off n=60, and the proposal must move toward higher p_d.**
   Those are two different fixes, and both are needed: allocation alone would not have produced a
   promotion from the existing ten candidates (only one had a positive delta at all), and proposal
   alone would still have to decide at a sample where the window is empty.

### 4.2 Change S1 — a positive control: invert the negative results (recovery curriculum)

**Design.** Seed the loop at a configuration whose deficit is known and large, and ask the operator to
recover the champion: seed `exec_k=2` (−30.36 pp, p_d≈0.41, MDE80(60)=24.7 → **promotable at n=60**);
seed `exec_k=4` (−23.33 pp, p_d≈0.33, MDE80(60)=21.4 → promotable); seed `prompt2` (−78.33 pp,
p_d=0.82, MDE80(60)=33.3 → promotable). Proposals are the neighbouring settings (`exec_k` 4, 6, 8;
prompt 0/1), applied through the *same* asserted-patch pipeline and evaluated through the *same*
gate; the promoted candidate is then certified on fresh episodes.

**Cost (measured rates: 10.9 s/episode idle, 0.18 GPU-h per 60-episode pilot, 0.61 GPU-h per 200):**
3 seed evaluations (0.55 h) + 6 proposals × 60 (1.1 h) + 1–2 certifications × 200 (1.2 h) ≈ **2.3
GPU-h**, ≈ 1 day of wall clock at idle rates, more under contention.

**What it proves.** The gate's **true-positive rate** — the number the paper currently cannot report.
It converts "0/10 promoted" from an ambiguous null into a confusion matrix: the gate promotes a
+30 pp effect and rejects a +1.7 pp one. It also shows the operator can produce a certifiable gain,
and that the pipeline (patch → preprocess assertions → pilot → gate → fresh-episode certification)
works end to end on a positive.

**What it does not prove.** That the loop discovers anything: the answer is in the vocabulary by
construction, so this is a calibration, not a demonstration of search. It must be reported as a
positive control, never as the headline improvement, or a reviewer will (correctly) call it a
strawman. It is also the only cheap way to falsify the gate itself: if a +30 pp, p_d=0.41 recovery is
*not* promoted, the gate is broken rather than conservative, and C2 collapses.

**Why it is legitimate.** Every measurement system needs a positive control; our A/A experiment is the
negative control. The sweep accidentally produced the material for the positive control by finding
three large negative effects. Inverting them is not relaxing the standard — the effect is larger than
the threshold, so no threshold is being weakened.

### 4.3 Change S2 — screen small, certify large (the allocation policy)

**Design.** Two stages, with the decision only at stage 2:

- **Stage 1 (screen, n=60, all candidates):** no promotion, whatever the delta. Output is a ranking
  and a measured `p_d` per candidate, used to compute that candidate's certifiability window.
- **Stage 2 (certify, fresh episodes, n=200–500, only screened candidates):** candidates with a
  stage-1 delta above a pre-registered screening bound (e.g. delta > 0, or > 1 null sd = 4.09 pp) are
  re-evaluated on the disjoint grid (states 0–19, n=200, extendable to 500). Promotion requires the
  guardrail at stage 2, with `MDE80` computed at the stage-2 n and the candidate's own `p_d`.

**Why screening on noise is still valid.** Selecting candidates on a noisy stage-1 delta biases the
*estimate* but not the *test*: the stage-2 sample is independent of the selection, and the McNemar
test at stage 2 controls the type-I error for the selected candidate. The cost of screening on noise
is that most screened candidates fail certification — which is the correct behaviour and is itself a
measurable quantity (the screen's precision).

**Cost.** 10 × 60 (1.8 h) + 2 × 200 (1.2 h) + 1 × 500 for the single winner (1.5 h) ≈ **4.5 GPU-h per
round**. The comparator, fixed-n=200 for all ten candidates, costs 12.1 h — 2.7× more for the same
decision quality on the winner.

**What it proves.** That the null was stage-dependent: at n=200 a p_d=0.10 candidate has a 3.6 pp
window and at n=500 a 5.9 pp window, so a genuine +5 pp effect is certifiable for ≈1.5 GPU-h. It also
gives C2 its efficiency claim: certified gain per GPU-hour versus fixed-n and versus the naive rule.

**What it does not prove.** It does not by itself produce a promotion from the existing ten
candidates — only H10 has a positive delta (+1.67 pp), and its own CI spans zero, so the expected
outcome is a failed certification. That is the honest result to report: **allocation fixes the
decision, not the search.** The search is fixed by S1 and S3.

### 4.4 Change S3 — proposal designed from certifiability (the operator contribution)

**Design.** Before proposing, measure `p_d` on a 10-episode probe (0.03 GPU-h per family) and compute
the window `W(n, p_d)` for the intended decision sample. Reject families whose window is empty; rank
the rest by expected certifiable effect, not by expected effect. Prefer mutations expected to move
many episodes in the positive direction (high `p_d`, positive sign) over "safe" tweaks (low `p_d`),
because the latter are uncertifiable no matter how good they are.

**Cost.** ≈ 0.3–0.5 GPU-h for a ten-family probe; no training.

**What it proves.** This is C1's scientific claim, and it is falsifiable: a promotability-aware
proposal distribution should produce a higher rate of certified promotions per GPU-hour than a
uniform proposal over the same vocabulary. On the existing sweep it retrodicts the null: crop, clip,
wait and re-anchor had `p_d` 0.10–0.28 (windows ≤ 3.8 pp at n=60) and effects within ±3.3 pp, i.e.
uncertifiable; prompt2 had a huge window and a −78 pp effect, i.e. certifiable but harmful. The
sweep was, in retrospect, sampling almost entirely from the uncertifiable region.

**What it does not prove.** That the loop finds *novel* improvements — a promotability prior is a
selection principle, not a generator. If the proposer stays human, C1 remains "a design principle for
choosing mutations", which is weaker than "an improvement operator". The honest version of C1 either
adds an automated proposer (an LLM that emits flag sets or patch diffs, validated by D4's machinery)
or is titled as a design principle.

### 4.5 Change S4 — multi-seed proposal, with the premise corrected

The brief lists "multi-seed proposal to reduce `p_d`". **That premise is wrong and should not go into
the paper.** `p_d` is the discordance between a candidate and its parent on the evaluation episodes;
it is a property of the pair, not of the training seed, and averaging seeds does not change it. What
multi-seed replication reduces is the variance of the *estimated recipe effect* across training runs —
which matters because the single completed model mutation (M02_augoff, −3.33 pp) rests on **one**
training seed, and the literature's norm is 3–4 (Eurekaverse "3 seeds"; DrEureka "3 random seeds";
RIPT-VLA "3 random seeds"; WebRL "four sets of experiments, each utilizing a distinct random seed").

**Design.** Make the **recipe** the unit of promotion: train k=3 seeds of the same recipe, evaluate
each at n=60, and require the mean paired effect to clear the gate (or use a hierarchical test with
seed as a random effect). **Cost:** 3 × 1.84 h training + 3 × 0.18 h evaluation ≈ **6.1 GPU-h per
recipe**; one recipe fits, two would consume half the remaining budget. **Proves:** seed robustness,
and it removes the strongest methodological objection to the model-axis claim. **Does not prove:**
anything about `p_d`, and it does not make a low-`p_d` mutation certifiable.

### 4.6 Change S5 — chain the rounds (make it a loop)

Every candidate was measured against the seed champion, so the "four rounds" are four parallel
batches and the naive-vs-guardrail comparison is a replay, not a run. **Design:** the parent is the
current champion; each round measures its candidates against that parent's records, and the parent is
re-run once per round (60 episodes, 0.18 h) so the reference is contemporaneous rather than archival
(the A/A null showed 6/60 flips of GPU nondeterminism, and the reference run is currently months-old
archival data). **Cost:** +0.18 h per round, ≈1 GPU-h for five rounds. **Proves:** compounding, and it
turns the null simulation into a measured multi-round result. **Does not prove:** anything about the
operator's quality on its own.

### 4.7 Change S6 — a mid-tier seed (the weakest of the options, and why)

Starting from a weaker policy raises the *available headroom* (the champion is +24.80 pp above the
reproduced baseline), but the binding quantity is the candidate-vs-parent `p_d`, which a mid-tier seed
does not guarantee. It is also the option most vulnerable to the "you beat a weak baseline" objection,
and it needs either an archived mid-tier checkpoint or a 1.84 h training run. **Cost:** ~2 GPU-h.
**Proves:** whether the null is a property of the seed's ceiling or of the mutation vocabulary — a
useful robustness check, not a contribution. **Recommendation:** run only if S1/S2 leave budget, and
use `step_10000`/`step_15000` if they still exist rather than training a new one.

### 4.8 Change S7 (stretch) — the bounded meta-level: the loop edits its own allocation policy

This is how the paper earns the word "recursive" without an LLM rewriting its own code.

**Design.** Generation k allocates its episode budget across mutation families according to what
generation k−1 learned about each family's certifiability (a bandit over families, reward = certified
promotions per GPU-hour). The **meta-edit is the allocation policy itself**, and it is accepted by an
*outer* certification test on held-out rounds: does the new policy certify more gain per episode than
the uniform policy, at the same false-promotion rate? If not, the policy is rolled back — the same
revert discipline Gödel Agent uses at the object level, applied one level up.

**Cost.** 3 rounds × 4 candidates × 60 episodes (2.2 h) + two held-out comparison rounds × 240
episodes (1.5 h) ≈ **3.7 GPU-h**. **Proves:** an actual instance of "the improved generation changes
the procedure that produces the next generation", validated by the same machinery as any other
candidate — filling the empty D9 column. **Does not prove:** that an LLM can rewrite arbitrary code
(the far stronger claim in `plan/EXPERIMENT_PLAN.md`), and it should not be sold as such.

### 4.9 The package, its cost, and its falsifiers

| change | GPU-h | wall clock at 10.9 s/ep | what it buys |
|---|---|---|---|
| S1 recovery curriculum (positive control) | 2.3 | ~1 day | gate TP rate; a non-empty improvement result |
| S2 screen → certify | 4.5 | ~2 days | allocation contribution; stage-dependence of the null |
| S3 promotability-aware proposal | 0.5 | hours | C1's scientific claim |
| S5 chained rounds | 1.0 | ~half day | a real loop; measured compounding |
| S7 bounded meta-level | 3.7 | ~1.5 days | the "recursive" claim, certified |
| **total** | **12.0** | | leaves ~13.8 GPU-h of the 25.8 remaining |
| S4 multi-seed (optional) | 6.1 | ~3 days | seed robustness of the model axis |
| S6 mid-tier seed (optional) | 2.0 | ~1 day | ceiling robustness |

**Wall clock is the binding constraint, not GPU-hours.** The measured episode cost rose from 10.9 s
(idle) to 42 s (shared) to ≈6 min (saturated) during the sweep; 12 GPU-h is ~1 day at idle rates and
could be a week under contention. Schedule S1 and S2 first — they are the two that convert the
paper's null into a result — and treat S7 as the stretch goal it is.

**Falsifiers, stated before running:**

- If S1 fails to promote a +30 pp, `p_d`=0.41 recovery, the gate is broken, not conservative: **C2
  collapses** and the 41.3 %-vs-0.06 % result becomes an artefact of an over-strict rule.
- If S1 promotes and S2's fresh-episode certification fails to replicate, the screen/certify design
  is wrong (or the effect is seed/episode-specific), and the allocation contribution is dead.
- If S3's promotability-aware proposal does not beat uniform proposal at equal GPU-hours on certified
  promotions, **C1's scientific claim is dead** and the operator reduces to engineering.
- If S7's learned allocation does not beat uniform on held-out rounds, drop the meta-level and title
  the paper "self-improvement with certification" — do not claim RSI.
- If S1 and S2 both work but S3 and S7 fail, the paper is still publishable as **C2 alone**: a
  measured certification rule with a positive control, a null calibration, and a budget policy.

**The guard against relaxing into noise-chasing** is structural, not a matter of discipline:

1. A promotion can only ever occur at stage 2, on episodes that stage 1 never touched.
2. The screening rule and the stage-2 sample size are pre-registered per round, before any candidate
   runs.
3. The report always contains both operating characteristics: false promotions under the measured
   null, and true promotions on the known-positive recoveries.
4. A stage-1 delta never promotes anything, however large. The largest stage-1 delta in the sweep
   (+1.67 pp) is exactly the case the rule exists to refuse.