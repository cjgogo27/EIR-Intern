---

## 3. Step 3 — the two-contribution split

### 3.1 The acceptance test a reviewer will apply

For each candidate split I ask the same four questions of each part, separately:

1. **Claim** — is there a sentence a reviewer can falsify?
2. **Artefact** — does the code that implements the claim exist?
3. **Separation** — is there a measurement that distinguishes the claim from a baseline at equal
   budget, on data not used to build it?
4. **Independence** — can a reviewer reject this part and still accept the other?

Part 3 and 4 are where both candidate splits currently fail, in different places.

### 3.2 Candidate (a): tri-partite artifact space (C1) + meta-level (C2), certification shared

**C1(a) — "RSI over a tri-partite space (model / harness / environment) is the contribution."**

| question | answer |
|---|---|
| claim | joint search over three axes yields gains a single-axis search does not (the plan's own falsifier: "tri-axis vs single-axis < 2 pp → dead", `plan/EXPERIMENT_PLAN.md` §2) |
| artefact | **partial**: two axes exist (six harness flags, one training recipe); **the environment axis has zero candidates**; no joint-search code, only a flat queue |
| separation | **none**: no positive effect on any axis; the only large effects are negative and single-axis |
| literature | each axis is individually old (Eurekaverse/DrEureka edit environments; DGM/SICA/Gödel edit code; SEAL/RIPT edit weights), so the novelty must be the *joint* gain — which nobody has shown and we cannot show |
| verdict | **not supportable now.** A reviewer sees a design-space taxonomy with no measurement of the space |

**C2(a) — "the meta-level: the generation rewrites the improvement procedure."**

| question | answer |
|---|---|
| claim | a loop that can edit its own improvement procedure beats the same loop with a fixed procedure at equal budget (plan: "same-budget RSI − SI < 3 pp → dead") |
| artefact | **none.** No code path edits the proposal set, the rule, the grids or the recipe; `grep -ril meta code scripts` finds nothing relevant |
| separation | **none**, and no instance of a meta-edit exists to measure |
| literature | the thinnest evidence in the corpus: D9 is an empty column (no paper validates a meta-edit separately); DGM deliberately fixes its search process; STOP's permissive version removed its own budget constraints and reward-hacked |
| verdict | **not supportable now**, and high-risk even with an instance: there is no accepted validation standard to borrow, and our own structural finding says small effects cannot be certified at the pilot sizes we can afford |

**The structural problem with (a).** Certification is the only part with measured evidence. C1(a) and
C2(a) are two unproven claims that both lean on it, so the paper reads as *one* contribution
(certification) with two speculative extensions. The independence test fails: a reviewer who rejects
the tri-partite claim and the meta-level claim is left with exactly the certification result — i.e.
the split did not buy a second contribution, it bought two liabilities.

### 3.3 Candidate (b): the improvement operator (C1) + acceptance/allocation (C2)

**C1(b) — "the improvement operator: proposal + mechanical application + search policy."**

| question | answer |
|---|---|
| claim | the operator finds certifiable improvements at a higher rate per GPU-hour than a baseline operator (uniform/random proposal over the same vocabulary) — *currently false as built* |
| artefact | **yes, but incomplete**: mechanical application is excellent (D4); the search policy is absent (uniform, one round); **the proposer is a human** |
| separation | **none yet**: 0 promotions in 10 candidates. A reviewer will read this as "the operator does not work", not "the operator is untested" |
| literature | the operator is where the field's contributions live (D1: 13/15 automate proposal); the two systems with real search policies (DGM's archive/parent selection, AlphaEvolve's MAP-Elites) both report large gains |
| verdict | **viable only if re-scoped and given a positive control.** As built, it is evidence *against* C1 |

**C2(b) — "acceptance and allocation: certification + budget."**

| question | answer |
|---|---|
| claim | a noise-aware certification rule, with an allocation policy that spends episodes where the decision is, certifies real gains at a controlled false-promotion rate and dominates the naive rule on replicated gain per GPU-hour |
| artefact | **half**: the rule exists and is pre-registered (`pair_stats.py`); the allocation policy does not (uniform n=60) |
| separation | **yes, and it is already measured**: same 10 measurements, two rules, 0/10 vs 1/10; measured null 0.06 % vs 41.3 % false promotion; 1.1 % replication of naive wins |
| literature | D6 is an empty column (novel); D7 says the allocation half is the state of the art and we are behind it — which makes fixing it a contribution rather than a risk |
| verdict | **supportable now for the rule; supportable after one experiment for the allocation** |

### 3.4 What the current results actually support

This is the part the task asks to be explicit about. Every measured result is assigned to a
contribution, and the assignment is deliberately conservative.

| measured result | supports C1(b) operator? | supports C2(b) certification? | reading |
|---|---|---|---|
| guardrail 0.06 % vs naive 41.3 % false promotion under the measured null | no | **yes** | the core C2 result |
| 1.1 % of naive promotions replicate on 200 fresh episodes | no | **yes** | the cost of the naive rule, quantified |
| 0/10 guardrail vs 1/10 naive on real candidates | **no — it is evidence against the operator as built** | **yes** | the rule's behaviour on real inputs; for C1 it is a null result |
| the one naive promotion is +1.67 pp = one episode, CI spanning zero | no | **yes** | the failure mode in one row |
| structural result: at n=60 and p_d ≤ ~0.13 the largest expressible effect is p_d, so no promotion is possible at any effect size | **constrains C1** (the proposal space must be designed around certifiability) | **yes** — it is a certifiability diagnostic | a property of the design, not of a candidate |
| measured A/A null: 6/60 flips, p_d=0.100, sd 4.09 pp | no | **yes** — it is the measuring instrument | reusable null-calibration protocol |
| large negative effects (exec_k=2 −30.4 pp; exec_k=4 −23.3 pp; prompt2 −78.3 pp, all p<0.003) | **motivates C1** (the vocabulary contains cliffs, not knobs) | **yes** — they are the only known-effect data we have, and they are true negatives for the gate | the pilot can detect large effects; it has never been shown to certify a positive one |
| 20/20 fingerprint after repo restoration; five preprocessing assertions | no | no | reproducibility asset, not a contribution |
| budget: 4.23 of 30 GPU-h used | no | no | the cap was never binding; the host was |

Two conclusions follow directly. **First, the strongest result in the project is a C2 result** — it is
about the decision rule, and it is measured against a null, with a control rule and a replication
test. **Second, the project currently has no positive evidence for any improvement contribution**: the
only positive delta in the sweep is one episode, and the loop promoted nothing. Any paper that
presents the current loop as evidence for an improvement method will be rejected on its own numbers.

### 3.5 Recommendation: split (b), with two re-scopings

**Recommend (b).** The literature evidence points the same way as the data:

1. **The operator is where a contribution can live, but only if it is re-scoped to certifiability.**
   The negative sweep is not a failure of the idea; it is a measurement of a badly designed proposal
   distribution: it proposed champion-like tweaks (p_d 0.06–0.28) whose maximum expressible effect is
   below the threshold, and one cliff (prompt2, p_d 0.78, −78 pp). Nothing in the corpus proposes
   *from* the certification arithmetic; DGM and AlphaEvolve propose from a database/archive and let
   the evaluator sort it out, which works when evaluation is cheap and deterministic. Ours is neither.
   A **promotability-aware proposal rule** — estimate p_d cheaply, reject families whose certifiability
   window `[MDE80(n,p_d), p_d]` is empty, prefer mutations expected to move many episodes in the
   positive direction — is a genuine, falsifiable operator contribution, and it is derived from C2
   rather than bolted on. That is what makes the two contributions interlock instead of compete.

2. **Certification should absorb allocation, and that is where the "recursive" claim can be earned.**
   The empty column (D9) and the contradicted one (D7) meet here: make the loop's *evaluation policy*
   the thing the meta-level edits. Concretely, generation k allocates episodes across mutation
   families according to what generation k−1 learned about their certifiability, and the meta-edit
   (the new allocation policy) is accepted by an **outer** certification test on held-out rounds:
   does the new policy certify more gain per episode than the old one, at the same false-promotion
   rate? This is a bounded, measurable meta-level (a bandit over families), not an LLM rewriting its
   own code. It has literature precedent for the mechanism (SICA's meta-agent selection, DGM's parent
   selection, MIPRO's surrogate-guided allocation) and it fills a hole nobody has filled: **no paper
   lets the loop edit its own evaluation policy, and DGM explicitly declines to.** It also keeps the
   paper honest: the recursion is over the *procedure for deciding*, which is exactly what the
   certification machinery can validate.

With that re-scoping the two contributions are:

- **C1 — a promotability-aware improvement operator**: proposal restricted to mutations that can be
  certified at the affordable sample size; mechanical application with asserted identity; a
  screen-small / certify-large search policy. *Evidence needed: certified promotions, and a win over
  a uniform-proposal baseline at equal GPU-hours.*
- **C2 — certification and allocation for self-improvement**: the guardrail, the measured null, the
  certifiability window, and the sequential controller (including, as the recursive instantiation,
  the loop editing its own allocation policy under an outer certification test). *Evidence needed:
  false- and true-promotion rates, replication, and certified gain per GPU-hour against fixed-n and
  naive.*

**Why not (a), in one sentence each.** The tri-partite claim describes an environment axis that has
zero candidates; the meta-level claim has zero instances and no literature standard for validating
one; and both would rest on the same certification result, so the split would not yield two
independent contributions. (b) yields two claims that can fail separately: the operator can fail to
find gains while certification stands, and certification can fail to control false promotions while
the operator stands.

### 3.6 What each part must show (the evidence checklist)

| part | minimum evidence for acceptance | have | missing |
|---|---|---|---|
| **C1 operator** | ≥3 promotions that replicate on fresh episodes; certified gain per GPU-hour vs a uniform/random-proposal baseline over the same vocabulary; at least one family the human list did not contain (if the proposer is automated) | 0 promotions; vocabulary fixed; mechanical application | a proposer or a promotability-aware proposal rule; a baseline operator; chaining across rounds; a positive control |
| **C2 certification** | false-promotion rate under a measured null (have); **true-promotion rate on known-large effects** (missing); replication rate of promoted candidates (simulated, not measured); certified gain per GPU-hour vs fixed-n and vs naive (missing); a stated decision rule with its assumptions | 0.06 % vs 41.3 %; 1.1 % replication; 0/10 vs 1/10; structural analysis; pre-registration | true-positive calibration; a completed replication; the allocation policy; a corrected MDE table |

The single largest hole is C2's missing **true-positive rate**. A gate that rejects everything has a
perfect false-positive rate and is useless; without a known-positive experiment, "0/10 promoted" is
ambiguous between "nothing was there" and "the gate cannot see". §4's first design change exists to
close exactly this hole.