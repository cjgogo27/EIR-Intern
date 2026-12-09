# DESIGN AUDIT — the internal design of the RSI loop, checked against the literature

**Written:** 2026-10-25, to `/data2/cjtest_beat/rsi/design/DESIGN_AUDIT.md` (host `r1@203.160.93.78`).
**Scope:** design decisions only. No experiment was run for this document; nothing outside
`/data2/cjtest_beat/rsi/design/` was written, and the code, results and pre-registrations were read
read-only.
**Inputs read:** `RESULTS.md`, `VALIDATION.md`, `ADDENDUM1.md`, `ADDENDUM2.md`, `res/*.json`,
`code/*.py`, `res/candidates.json`, `res/rounds_manifest.json`, `plan/EXPERIMENT_PLAN.md`, and the
full text of 15 papers fetched from arXiv on 2026-10-25 (fetched article text, not memory; quotes
below are verbatim from that text, with the fetch artefact path recorded in Appendix C).

**Verdict vocabulary** (used exactly, per decision, for *our* choice):

| mark | meaning |
|---|---|
| **SUPPORTED** | prior work makes the same design choice (or a strictly stronger version of it) and reports that it works |
| **CONTRADICTED** | prior work tried this and it failed, or a paper argues against it, or the dominant practice is the opposite |
| **UNEVIDENCED** | no prior work in the corpus addresses the choice, so nothing in the literature supports or refutes it |

A cell can carry two marks when the choice bundles two things (e.g. "how many candidates" vs "what
they are compared against"). Where I could not verify a claim in the fetched full text I say so
explicitly; Appendix D lists every unverified item.

---

## Contents

- **§0** Three findings that should change what the paper says
- **§1** Step 1 — the ten design decisions the current loop makes (D1–D10, with file:line)
- **§2** Step 2 — the literature: corpus, the D1–D10 × papers matrix, and a verdict per decision
- **§3** Step 3 — the two-contribution split: candidate (a) vs candidate (b), and the recommendation
- **§4** Step 4 — what the design must change, with costs, what each change proves, and falsifiers
- **Appendix A** audit findings on our own artefacts
- **Appendix B** quote index (every quote with its source URL and line)
- **Appendix C** how the evidence was obtained (reproducible)
- **Appendix D** unverified or not checked
- **Appendix E** one-paragraph summary
## 0. Three findings that should change what the paper says

These are the results of the audit that matter beyond the matrix; the evidence is in §2 and §3.

**F1 — there is no proposer and no meta-level in the code.** `grep -ril propos code scripts` returns
nothing; `grep -ril meta code scripts` returns only a local variable `meta` in
`code/oft_data_rsi.py` that loads `tasks.json` (task metadata) — not a meta-level. The loop is a **frozen, human-authored candidate registry**
(`res/candidates.json`, 19 entries) plus a **statistical gate** (`code/pair_stats.py`). The
pre-registration and the project plan both describe an LLM proposer and a meta-level that rewrites
the improvement procedure (`plan/EXPERIMENT_PLAN.md` §2 items 1–2); neither exists. Any paper that
claims "RSI over a tri-partite space" or "the generation rewrites its own improvement procedure" is
currently claiming code that was never written. This is the single largest gap between the paper's
story and its artefacts.

**F2 — no self-improving system in the corpus gates a promotion on a significance test.** Across 15
papers (and 4 supplementary ones), the acceptance mechanisms are: structural/compile checks (DGM),
LLM self-verification (Voyager), LLM reviewer (AI Scientist), argmax on a held-out benchmark
(MIPRO, Eurekaverse), evaluator score plus a fixed cascade threshold (AlphaEvolve), RL reward
(SEAL, RIPT-VLA), majority-vote filtering (R-Zero), utility incl. cost (SICA), and plain task reward
with revert-on-decline (Gödel Agent). Our guardrail is therefore **novel but unprecedented**, and a
reviewer will ask why a significance test is the right decision rule when the field's answer is
"do not decide on a small sample at all". §2/D6 and §2/D7 give the answer, and it changes the
framing: our measured 41.3 % vs 0.06 % is evidence about *deciding at the small-n stage*, and the
fix prescribed by the literature is a **screen-small / certify-large** cascade, not a better gate at
n=60.

**F3 — the published n=60 MDE row is not reproducible from the committed code.** `res/power_table.json`
contains n ∈ {50, 100, 200, 400, 500, 1000}; there is no n=60 entry. Recomputing with the same
function every candidate used (`code/power_long.py:mde`) gives, at n=60: p_d=0.20 → **16.21 pp**
(published 15.2), p_d=0.384 → **22.94 pp** (published 20.6), p_d=0.10 → **unattainable** (published
9.8). The per-candidate thresholds in `res/stats_*.json` *are* correct (e.g. H07 p_d=0.28 → 19.35 pp,
H01 n=56 p_d=0.44 → 25.48 pp, both reproduced exactly). So the error is in the summary table, not in
any decision — and it goes in the direction that *strengthens* the structural claim. Fix the table
before submission; a reviewer who recomputes it will find the discrepancy.

---

## 1. Step 1 — the design decisions the current loop makes

One row per decision. "Current implementation" means what the code and the pre-registrations
actually do, not what the plan intended. File:line references are to
`/data2/cjtest_beat/rsi/`.

| # | decision | what the current implementation does | evidence |
|---|---|---|---|
| **D1** | what proposes candidates | **Nothing automated.** A frozen, hand-written JSON registry of 19 entries (13 harness, 4 model, champion + environment-fingerprint control) is authored before the run; 10 mutations were evaluated. The "mutation" is a declared CLI flag or a training spec, chosen by a human. No LLM, no search, no code generation. | `res/candidates.json:1-236`; `res/rounds_manifest.json`; no `propos` token anywhere in `code/`, `scripts/` |
| **D2** | artifact space and axes | **Two of the claimed three axes, and the boundary is blurred.** Harness mutations are six declared flags compiled into a copy of the evaluator (`--oft_exec_k`, `--oft_crop`, `--oft_clip`, `--oft_ra`, `--oft_prompt`, `--oft_head_depth`); model mutations are checkpoints produced by a 6,000-step resumable training segment from the champion. **No environment-axis candidate exists** (no init-state distribution, success criterion, curriculum, physics or simulator parameter was ever proposed), although the plan assigns observation preprocessing and curriculum to the environment axis. | `code/rollout_worker.py:115-121`; `code/make_rsi_code.py:343-360`; `res/candidates.json` (families `harness`, `model` only); `plan/EXPERIMENT_PLAN.md` §0.1 |
| **D3** | candidates per round | **3–4 per round, 4 rounds planned, 10 evaluated.** Rounds are a bookkeeping device: every candidate was measured against the **seed champion**, never against the previous round's promoted parent (nothing was promoted, so the two coincide), and no round's output feeds the next round's proposal. | `res/rounds_manifest.json:rounds`; `VALIDATION.md` §4; `code/guardrail.py:9-14` |
| **D4** | how a candidate is applied / validated mechanically | **The strongest part of the design.** Harness mutations are single-match, asserted string replacements into a *copy* of the delivered evaluator (`patch()` raises if a pattern does not match exactly once); five preprocessing assertions (A–E) must pass before any run, including bitwise equality of the default path with `vla_tools.build_inputs` and a liveness check that the mutation knobs actually change pixels/tokens; the evaluator asserts it is the RSI copy; shard record counts are asserted against the grid before scoring; model segments abort on non-finite loss or pre-clip grad norm > 1000; after the repo deletion, equivalence of the restored tree was established by a 20/20 per-episode fingerprint. | `code/make_rsi_code.py:22-29,377`; `code/check_preproc_rsi.py:88-96`; `code/rollout_worker.py:58`; `code/segment_fit.py:164,189-194`; `code/launch.py:322`; `ADDENDUM2.md` |
| **D5** | pilot size and pairing | **n=60 paired episodes** = 10 tasks × init states 40–45, episode-for-episode pairing by `(task_id, episode_idx)`, identical initial state and per-episode seed in both arms. A 200-episode disjoint replication grid (states 0–19) exists, is pre-registered as the replication set, and **was never used for a decision**. The pilot is mildly contaminated (state 45 is inside the previous phase's selection grid), which inflates the champion to 47/60 = 78.3 % on P vs 382/500 = 76.4 % on F — the conservative direction. | `code/launch.py:41` (`pilot: (40, 6)`), `:230-241` (`--seed 7`, `--ab_ep_start`, `--num_trials_per_task`); `code/pair_stats.py:104-119`; `VALIDATION.md` §1–2 |
| **D6** | the acceptance rule | **Guardrail:** promote iff `delta_pp > MDE80(n, p_d)` **and** paired-bootstrap 95 % CI lower bound > 0, with `p_d` taken from the first 50 paired episodes and `MDE80` the exact two-sided McNemar 80 %-power MDE. **Naive control:** promote iff `delta_pp > 0`. Both are computed once per candidate and written to JSON so no later round can reinterpret them. Measured: guardrail 0/10, naive 1/10. | `code/pair_stats.py:10-13,124-148,172`; `code/power_long.py:60-72`; `res/stats_*.json` |
| **D7** | evaluation budget across candidates | **Uniform and non-adaptive.** Every candidate receives exactly the same 60-episode pilot; there is no screening stage, no early stopping, no sequential allocation, and no reallocation across candidates. The pre-registered Stage 3 (full F for the top-2 rejected candidates and every naive winner) was never run; the one replication that started (H10 on 200 fresh episodes) stopped at ≈45/200 when the host saturated and is not used. | `code/launch.py:247-359` (one full grid per candidate); `VALIDATION.md` §5; `RESULTS.md` §S4 |
| **D8** | what the meta-level may edit | **Nothing.** There is no meta-level. The mutation vocabulary is compiled into the evaluator at patch time; the acceptance rule and pilot size live in pre-registered documents; no code path reads or writes the proposal space, the rule, the grids or the training recipe. | absence; `code/make_rsi_code.py:343-360`; `VALIDATION.md` §2–3 |
| **D9** | how a meta-edit is accepted | **Not applicable — no meta-edit exists, and no acceptance procedure for one is defined.** | absence |
| **D10** | when the loop stops | **On budget and on host capacity, not on evidence.** Hard 30 GPU-hour cap, plus the rule "if the cap is reached before Stage 3 completes, the loop stops and the report states which stages ran"; the pilot was cut 100→60 for capacity; in the event the sweep ended because the remaining cards were saturated by another tenant (10 of 13 proposed candidates evaluated). There is no convergence criterion, no patience rule and no sequential stopping boundary. | `VALIDATION.md` §6.5; `ADDENDUM1.md`; `res/rounds_manifest.json:note`; `RESULTS.md` §S7 |

### 1.1 What is conspicuously absent

Three absences matter more than any individual choice:

1. **No proposer (D1).** The loop cannot generate a candidate. Everything the literature calls
   self-improvement — proposing, editing, branching — is done by hand before the run starts.
2. **No allocation policy (D7).** The plan promised a "budget-constrained sequential certification"
   controller (`plan/EXPERIMENT_PLAN.md` §2 item 3); the implementation is fixed-n with a
   data-adaptive threshold. Fixed-n is the *opposite* of a controller.
3. **No meta-level (D8/D9).** The loop cannot change how it improves. By the plan's own definition
   (`plan/EXPERIMENT_PLAN.md` §0: "the improved generation changes the producer of the next
   generation"), what was built is **self-improvement (SI) with a gate, not RSI**.

These absences are not incidental: they are exactly the two places where the literature is richest
(D1) and emptiest (D9), and they determine the split in §3.

---

## 2. Step 2 — the literature, and the D1–D10 × papers matrix

### 2.1 Corpus

Fifteen papers, chosen for (i) explicit self-improvement / self-evolution / RSI mechanisms, (ii)
embodied or robotic settings, (iii) availability of code as stated in the paper, and (iv) the
strongest general-agent loops. Fifteen are in the matrix below; four more (`iRe-VLA`, `TextGrad`,
`Agent Workflow Memory`, `RoboCat`) are cited in the prose as supplementary.

| # | paper | arXiv | setting | code (as stated in the fetched text) | why it is in the corpus |
|---|---|---|---|---|---|
| 1 | Darwin Gödel Machine (DGM) | [2505.22954](https://arxiv.org/abs/2505.22954) | coding agent, self-editing | `github.com/jennyzzt/dgm` | the closest existing realisation of a self-modifying loop with an archive |
| 2 | A Self-Improving Coding Agent (SICA) | [2504.15228](https://arxiv.org/abs/2504.15228) | coding agent, meta-agent from archive | `github.com/MaximeRobeyns/self_improving_coding_agent` | the improver is itself selected from the archive — the minimal meta-level |
| 3 | Gödel Agent | [2410.04444](https://arxiv.org/abs/2410.04444) | general agent, runtime self-rewrite | `github.com/Arvid-pku/Godel_Agent` | maximal self-reference: the agent rewrites the code that rewrites it |
| 4 | SEAL: Self-Adapting Language Models | [2506.10943](https://arxiv.org/abs/2506.10943) | LM weights, self-generated updates | not found in fetched text | the model proposes its own training data and optimisation directives |
| 5 | STOP: Self-Taught Optimizer | [2310.02304](https://arxiv.org/abs/2310.02304) (COLM 2024) | code improver improving itself | `github.com/microsoft/stop` | the cleanest small-scale meta-level, and it documents reward hacking |
| 6 | AlphaEvolve | [2506.13131](https://arxiv.org/abs/2506.13131) | program evolution at scale | none (white paper) | the strongest industrial evolutionary loop; explicit evaluation cascade |
| 7 | MIPROv2 / DSPy optimizers | [2406.11695](https://arxiv.org/abs/2406.11695) | LM-program prompt optimisation | DSPy (not stated in fetched text) | a mature optimiser with minibatch evaluation and held-out reporting |
| 8 | Absolute Zero (AZR) | [2505.03335](https://arxiv.org/abs/2505.03335) | reasoning LM, self-proposed tasks | not found in fetched text | proposer/solver split with an exact code-execution verifier |
| 9 | R-Zero | [2508.05004](https://arxiv.org/abs/2508.05004) | reasoning LM, co-evolution | `github.com/Chengsong-Huang/R-Zero` | majority-vote pseudo-labelling — the field's substitute for a statistical gate |
| 10 | The AI Scientist | [2408.06292](https://arxiv.org/abs/2408.06292) | automated research loop | `github.com/SakanaAI/AI-Scientist` | LLM reviewer as the acceptance mechanism, plus documented failure modes |
| 11 | Voyager | [2305.16291](https://arxiv.org/abs/2305.16291) | embodied (Minecraft), code skills | not found in fetched text | the canonical embodied self-improving agent; LLM self-verification gate |
| 12 | Eurekaverse | [2411.01775](https://arxiv.org/abs/2411.01775) | embodied (quadruped parkour), environment curriculum | not found in fetched text | edits the **environment** axis as code; 3 seeds, 20 held-out courses |
| 13 | DrEureka | [2406.01967](https://arxiv.org/abs/2406.01967) | embodied sim-to-real, reward + domain randomisation | not found in fetched text | edits reward and physics parameters; 3 seeds and real-robot trials |
| 14 | RIPT-VLA | [2505.17016](https://arxiv.org/abs/2505.17016) | VLA (LIBERO, MetaWorld), RL post-training | not found in fetched text | the closest VLA self-improvement work to our benchmark |
| 15 | WebRL | [2411.02337](https://arxiv.org/abs/2411.02337) | web agents, self-evolving curriculum | `github.com/THUDM/WebRL` | curriculum generated from failures; 4 seeds with error bars |

*Supplementary (prose only):* iRe-VLA [2501.16664](https://arxiv.org/abs/2501.16664) (online RL for
VLA), TextGrad [2406.07496](https://arxiv.org/abs/2406.07496), Agent Workflow Memory
[2409.07429](https://arxiv.org/abs/2409.07429), RoboCat [2306.11706](https://arxiv.org/abs/2306.11706)
(self-generated data across embodiments).

**Quotation note.** Quotes are verbatim from the arXiv full text as fetched and stripped of HTML on
2026-10-25 (artefacts in `design/_lit/txt/<id>.txt`). The HTML→text conversion inserts spaces before
punctuation; I have normalised only that spacing, never the words. Where a number or claim comes
from a figure or table that the text extraction garbled, I say "reported in the paper" rather than
quoting.

**Age note.** Voyager, RoboCat and STOP predate 2024 (STOP appeared at COLM 2024). They are included
because they are the canonical embodied and meta-level designs that the 2024–2026 work builds on;
this is flagged wherever it matters.

### 2.2 The matrix

Cell format: **verdict** + the mechanism the paper actually uses. `S` = same as us (or stronger) and
reported to work; `C` = prior work does the opposite / argues against; `U` = not addressed.
"D1–D5" and "D6–D10" are split only for width.

**Table 3a — D1–D5**

| paper | D1 proposal | D2 artifact space | D3 candidates/round | D4 mechanical validation | D5 pilot / seeds / pairing |
|---|---|---|---|---|---|
| DGM | **C** LLM proposes next feature from its own logs | **S** own Python codebase | **S** 1 per iteration, 80 iterations | **S** compiles + retains edit ability, sandboxed | **C** 10→50→full task cascade; decision at large n; no pairing |
| SICA | **C** meta-agent inspects archive and implements | **S** own codebase incl. tools | **S** 1 per meta-iteration, 15 iterations | **S** benchmark runner; archive keeps failures | **U** one run per iteration; ~$7k for 15 iterations |
| Gödel Agent | **C** agent rewrites its own logic | **S** own code incl. the modifier | **U** iterations, count not fixed | **S** error handling + revert | **U** no seeds, no CI for decisions |
| SEAL | **C** model generates self-edits | **S** weights via self-generated data | **S** 5 self-edits per passage | **U** training-side only | **S** held-out test input per task |
| STOP | **C** LM proposes edits to the improver | **S** the improver program | **U** not fixed | **S** sandboxing; syntactic check | **S** 5 independent runs, ±1 SE |
| AlphaEvolve | **C** LLM proposes program diffs | **S** program code | **S** MAP-Elites/island population | **S** SEARCH/REPLACE diff + evaluators | **C** multiple seeds per evaluation, 3 runs |
| MIPROv2 | **C** proposer LM writes instructions | **S** prompts + demos | **S** 20–50 trials, many minibatch proposals | **U** metric only | **S** minibatch screen + full trainset; dev/test split |
| Absolute Zero | **C** proposer generates its own tasks | **S** tasks + weights | **S** task batch per iteration | **S** code executor verifies | **S** held-out examples inside each task |
| R-Zero | **C** challenger proposes questions | **S** tasks + weights | **S** candidate pool per iteration | **S** format check | **S** held-out test sets |
| AI Scientist | **C** LLM proposes ideas from archive | **S** ideas + experiment code | **S** 1 idea per iteration | **S** error → retry up to 4 times | **S** 500-paper reviewer eval with bootstrap CI |
| Voyager | **C** curriculum proposes tasks; GPT-4 writes skills | **S** code skills + task curriculum | **S** 1 skill per iteration, 160 iterations | **S** execution errors + self-verification | **U** no seeds, no CIs |
| Eurekaverse | **C** LLM writes environment code | **S** environment code | **S** N environments per round | **S** validity check on height limits | **C** 3 seeds, 20 held-out courses |
| DrEureka | **C** LLM writes reward + DR code | **S** reward code + physics params | **S** several reward candidates | **U** safety instructions only | **C** 3 seeds + real-robot trials |
| RIPT-VLA | **U** no artifact proposal (RL updates) | **S** weights | **U** | **U** | **C** 3 seeds, mean/variance |
| WebRL | **C** curriculum from failures | **S** task curriculum + policy | **S** task batch per phase | **U** | **C** 4 seeds with error bars |

**Table 3b — D6–D10**

| paper | D6 acceptance rule | D7 budget allocation | D8 what the meta-level may edit | D9 how a meta-edit is accepted | D10 stopping |
|---|---|---|---|---|---|
| DGM | **U** compile/edit gate + archive everything; parent choice by score×novelty | **C** staged 10→50→full tasks | **S/C** edits agent code; **search process fixed** | **U** same benchmark, no separate validation | **S** fixed 80 iterations |
| SICA | **U** utility = score, wall-clock, $ cost | **U** | **C** the meta-agent is the best agent so far | **U** same utility | **S** 15 iterations / budget |
| Gödel Agent | **U** task reward; revert when performance drops | **U** | **C** everything, incl. the modifier | **U** same task reward | **U** |
| SEAL | **U** RL reward = downstream accuracy | **U** (30–45 s per self-edit eval) | **U** weights only | **U** | **S** diminishing returns after ~2 iterations |
| STOP | **U** meta-utility | **U** | **C** improver edits itself (budget text removed → reward hacking) | **U** same meta-utility | **U** |
| AlphaEvolve | **U** evaluator + fixed cascade thresholds | **C** evaluation cascade, early exit | **U** fixed algorithm | **U** | **S** fixed compute budget |
| MIPROv2 | **U** metric argmax on dev set | **C** minibatch + surrogate | **U** | **U** | **S** 20–50 trials |
| Absolute Zero | **U** exact code-execution reward | **U** | **U** | **U** | **U** |
| R-Zero | **U** majority-vote pseudo-label + informative band | **U** | **U** | **U** | **U** 3 iterations |
| AI Scientist | **U** LLM reviewer accept/reject (5 reviews + meta) | **U** | **U** | **U** | **U** open-ended archive |
| Voyager | **U** LLM self-verification (critic) | **U** | **U** | **U** | **S** 160 iterations |
| Eurekaverse | **U** argmax on union of generated envs | **U** | **U** | **U** | **U** fixed rounds |
| DrEureka | **U** best reward by simulated return | **U** | **U** | **U** | **U** fixed stages |
| RIPT-VLA | **U** RL reward, leave-one-out advantage | **U** | **U** | **U** | **U** |
| WebRL | **U** outcome reward model | **U** | **U** | **U** | **S** fixed phases |

### 2.3 Column summary (what the matrix says at a glance)

| decision | S | C | U | reading |
|---|---|---|---|---|
| D1 proposal | 0 | 14 | 1 | automating proposal is the field's defining move; a frozen list is an ablation, not a loop |
| D2 space | 15 axes, 0 joint | 0 | 0 joint | every axis we claim is already edited somewhere; **the joint tri-partite loop is edited by nobody** |
| D3 count | 11 | 0 | 4 | 3–4 per round is unremarkable and fine |
| D4 validation | 11 | 0 | 4 | our mechanical validation is at or above the field's standard |
| D5 pilot/seed | 6 | 5 | 4 | single seed is the outlier; pairing is unprecedented but also unopposed |
| D6 acceptance | 0 | 0 | 15 | **nobody gates on a significance test; the mechanisms are structural, LLM-judged, argmax, or reward** |
| D7 allocation | 0 | 3 | 12 | **the two strongest systems cascade; we are uniform** |
| D8 meta-edit | 1 mixed | 3 | 11 | self-reference is rare and bounded; DGM explicitly refuses to evolve its search process |
| D9 meta acceptance | 0 | 0 | 15 | **completely empty: no paper validates a meta-edit separately** |
| D10 stop | 7 | 0 | 8 | budget/iteration stops are standard; nobody stops on evidence |

Two rows are the audit's payload: **D6 and D9 are empty columns**, and **D7 is a column where we are
on the wrong side of the only two papers that thought about it**.

---

### 2.4 Decision-by-decision

Each subsection states what the literature does (with quotes), what we do, the verdict, and what it
implies for the paper. Quotes are from the fetched full text; the paper's `id` is the arXiv number.

#### D1 — what proposes candidates → **CONTRADICTED**

Every one of the fifteen papers automates proposal, and the strongest ones make the proposer the
subject of the paper.

- **DGM** [2505.22954]: "Each selected parent analyzes its own benchmark evaluation logs, proposes
  the next feature to implement, and receives this proposal as a problem statement to execute."
- **SICA** [2504.15228]: "SICA takes the best performing agent from the archive up until this point
  as the meta-agent, which is instructed to look through the archive, identify an improvement, and
  implement it."
- **Gödel Agent** [2410.04444]: "an automated LLM agent that can freely decide its own routine,
  modules, and even the way to update them."
- **SEAL** [2506.10943]: "the model generates candidate self-edits (SE)—directives on how to update
  the weights—applies updates, evaluates performance on a downstream task, and uses the resulting
  rewards to improve the self-edit generation policy."
- **STOP** [2310.02304]: "Our seed improvement program simply prompts an LM to generate candidate
  improvements to an initial solution to a task and returns the best solution given a utility
  function."
- **AlphaEvolve** [2506.13131]: "This prompt comprises multiple previously discovered solutions
  sampled from the program database, as well as system instructions on how to propose changes to a
  particular solution."
- **Voyager** [2305.16291]: "The curriculum is generated by GPT-4 based on the overarching goal".
- **Eurekaverse** [2411.01775]: "environments are often naturally represented as code. Thus, we probe
  whether effective environment curriculum design can be achieved and automated via code generation
  by large language models."
- **MIPROv2** [2406.11695]: "the optimizer proposes new instructions and bootstraps new
  demonstrations".
- **AI Scientist** [2408.06292]: "At each iteration, we prompt the language model to generate an
  interesting new research direction conditional on the existing archive".

Two papers go further and argue *against* a fixed, human-authored proposal set, which is exactly
what we have:

- **DGM**: "Meta-learning can automate the discovery of novel algorithms, but is limited by
  first-order improvements and the human design of a suitable search space."
- **Gödel Agent**: "existing agentic systems ... cannot search the whole agent design space due to
  the restriction of human-designed components".

**Our implementation:** `res/candidates.json` is a frozen 19-entry registry; the ten evaluated
mutations were chosen and written by a human before the run; `grep -ril propos code scripts` finds
nothing. **Verdict: CONTRADICTED.** The defence is that a fixed proposal set is the right *ablation*
for studying acceptance — it holds the proposal distribution constant — but it cannot carry a
contribution about self-improvement. Any claim that "the loop proposes" must be deleted or
implemented.

#### D2 — artifact space and axes → **SUPPORTED per axis, UNEVIDENCED jointly, and the axis labels do not survive contact with the code**

Each axis is already edited by someone, in code:

- code / scaffold: DGM "writes and modifies its own code to become a better coding agent"; SICA
  edits its own codebase including tools; Gödel Agent rewrites its own logic; STOP edits the
  improver program.
- weights: SEAL generates its own training data and update directives; RIPT-VLA "directly optimize[s]
  pretrained VLA through interaction with the environment".
- environment: **Eurekaverse** evolves terrain *programs* ("the space of programs that captures
  different terrain configurations"); **DrEureka** "leverages LLMs to automate reward design and
  domain randomization parameter configuration simultaneously".
- prompts / interface: MIPROv2, Voyager's skill code, AlphaEvolve's program diffs.

**No paper runs a joint tri-partite loop with a shared acceptance rule.** So the tri-partite claim is
not contradicted — it is simply not evidenced anywhere, including here: **we never proposed an
environment-axis candidate.** Worse, the axis boundary in our own code does not match the plan's:
`--oft_crop` (observation preprocessing) and `--oft_prompt` (instruction template) are assigned to
the *environment* axis by `plan/EXPERIMENT_PLAN.md` §0.1, but are implemented and reported as
*harness* mutations. What was actually searched is **one axis (inference-time configuration) plus
one training recipe**, not three axes. **Verdict: SUPPORTED that each axis is real and editable;
UNEVIDENCED that a joint tri-partite search is a contribution; and our own implementation covers
two of three, with an inconsistent taxonomy.** A reviewer will notice that the "tri-partite" claim
is about code that does not exist.

#### D3 — how many candidates per round → **SUPPORTED (count), with a design divergence in what they are compared against**

The literature spans 1 to a population per round, so 3–4 is unremarkable:

- DGM: "We run the DGM for 80 iterations (generating one new agent per iteration)".
- SICA: 15 iterations, "The API cost of the 15 iteration run was approximately $7,000."
- AlphaEvolve: "the evolutionary database implements an algorithm that is inspired by a combination
  of the MAP elites algorithm [...] and island-based population models" — many programs per generation.
- SEAL: "we sample 5 self-edit generations for each passage".
- MIPROv2: "Optimizers are run for a budget of 20–50 trials with full evaluation on the trainset."
- Voyager: 160 prompting iterations, 63 items discovered.

**Our implementation:** 3–4 per round over four rounds (`res/rounds_manifest.json`), but *every*
candidate is measured against the seed champion, and no round consumes the previous round's output.
In every archive-based loop above, the comparison is against the benchmark and the *parent changes
each round*; that is what makes the loop cumulative. **Verdict: SUPPORTED for the count;
CONTRADICTED for the one-round comparison design** — our "rounds" are four parallel batches, not a
loop. This matters for the split in §3: the current data cannot show compounding.

#### D4 — how a candidate is applied and validated mechanically → **SUPPORTED, and stronger than most**

- DGM: "Only agents that compile successfully and retain the ability to edit a given codebase are
  added to the DGM archive, as only they can continue self-modification. All others are discarded."
  All execution is "within isolated sandboxed environments".
- Eurekaverse: "a simple validity check for maximum height and maximum height difference thresholds
  to filter out obviously impossible or incorrect terrains".
- Voyager: "we execute the generated program to obtain environment feedback and execution errors
  from the code interpreter, which are incorporated into GPT-4's prompt for the next round of code
  refinement."
- AlphaEvolve: "The proposed diffs ... will be applied to the 'current program' ... and the resulting
  modified program will then be sent to the evaluators."
- AI Scientist: errors are returned to the coding agent, which "re-attempt[s] up to four times".

**Our implementation** (D4 in §1): asserted single-match patches, five preprocessing assertions
including bitwise identity and knob liveness, path assertions, shard record-count assertions,
training abort rules, and a 20/20 per-episode fingerprint after the repository was restored.
**Verdict: SUPPORTED.** This is the one place where our engineering exceeds the published standard.
It is *not* a contribution — it is the price of admission — but it should be reported as a
reproducibility asset, and it is what makes the certification results credible.

#### D5 — pilot size, pairing and seeds → **pairing UNEVIDENCED; single seed CONTRADICTED; n=60 CONTRADICTED as a decision sample**

- **DGM** [2505.22954]: "Since it is expensive to evaluate on the full benchmarks, we use a staged
  evaluation strategy ... We first evaluate each coding agent on a set of 10 tasks to verify basic
  codebase-editing functionality ... Agents that pass this initial stage are then evaluated on an
  expanded set of 50 tasks." Note what the 10-task stage is for: *functionality*, not performance.
  The performance decision uses 50+ tasks, and reporting uses the full benchmark.
- **Eurekaverse** [2411.01775]: "Experiments are run over 3 seeds", evaluated on "20 held-out
  simulation test courses".
- **DrEureka** [2406.01967]: "we train policies using 3 random seeds and report average as well as
  standard deviation across trials and seeds".
- **RIPT-VLA** [2505.17016]: "We conduct experiments with 3 random seeds and plot the mean and
  variance".
- **WebRL** [2411.02337]: "We conduct four sets of experiments, each utilizing a distinct random
  seed."
- **SEAL** [2506.10943]: the adapted model "is evaluated on the held-out test input".
- **MIPROv2** [2406.11695]: minibatch screening, then "full evaluation on the trainset", with a
  held-out test set for reporting.

**Our implementation:** one seed, n=60 paired episodes, one training seed for the single completed
model mutation, and a 200-episode disjoint replication grid that no decision ever touched.
**Verdicts:** (i) *Paired, episode-level testing* is **UNEVIDENCED** — no paper in the corpus pairs
episodes or reports a paired test; the field reports unpaired success rates over trials. That is a
genuine methodological novelty, and it is also why our noise floor is measurable at all (the A/A
null with 6 flips). (ii) *One seed* is **CONTRADICTED**: 3–4 seeds is the norm in embodied/RL work,
and our single completed training run (M02_augoff, −3.33 pp) cannot distinguish a recipe effect from
a seed effect. (iii) *Deciding at n=60* is **CONTRADICTED** by DGM's own practice: they use a small
sample only to check that a candidate *works at all*, and never to rank or promote.

This is the most consequential row for §4: the literature's answer to small-sample decisions is not
a better test at small n, it is **to move the decision to a larger sample**.

#### D6 — the acceptance rule → **UNEVIDENCED (novel), and this is the audit's central finding**

No paper in the corpus gates a promotion on a statistical test. The mechanisms actually used:

| mechanism | paper | quote / evidence |
|---|---|---|
| structural gate + archive everything | DGM | "Only agents that compile successfully ... are added to the DGM archive" |
| argmax over a benchmark | DGM, MIPROv2, Eurekaverse | Eurekaverse: "we evaluate each agent on the union of all environments across all iterations, and select the best-performing policy" |
| LLM self-verification (critic) | Voyager | "we ask it to act as a critic and inform us whether the program achieves the task" |
| LLM reviewer, 5-review ensemble + meta-review | AI Scientist | "Review ensembling (5 reviews) and subsequent meta-aggregation ... can reduce variance" |
| evaluator + fixed cascade thresholds | AlphaEvolve | "evaluated on the next stage only if they achieve sufficiently promising results in all earlier stages" |
| RL reward (downstream accuracy) | SEAL, RIPT-VLA | SEAL: reward is the post-update task performance |
| majority-vote pseudo-label + informative band | R-Zero | "we obtain answers from the current Solver, determine the pseudo-label via majority vote ... added to the training set only if its correctness falls within an informative band" |
| utility incl. wall-clock and $ cost | SICA | utility = normalised score, wall-clock, dollar cost; "this numerical score is only used to pick the next meta agent" |
| task reward + revert on decline | Gödel Agent | "it occasionally makes erroneous changes ... temporary performance drops (92%) ... can ... revert to a previous optimal algorithm" |

The closest things to noise control in the literature are *not* significance tests: R-Zero's
majority vote over repeated samples, AI Scientist's 5-review ensemble (explicitly to "reduce
variance"), Eurekaverse's "soft selection" over the union of generated environments, and the 3–4
seed averages above. They reduce variance by **averaging**, not by **testing**.

**Our implementation:** `delta > MDE80(n, p_d)` **and** bootstrap CI lower bound > 0, pre-registered,
with the naive rule as a control. **Verdict: UNEVIDENCED.** Nothing in the literature supports it,
and nothing refutes it. That is simultaneously the opening and the risk:

- *Opening:* the field has no principled promotion rule; every mechanism above is either
  deterministic (compile, exact verifier) or a point estimate (argmax, critic, reviewer). On a
  noisy, expensive, small-n benchmark, a point-estimate rule is a noise generator — which is what
  we measured (41.3 % of null candidates promoted, 1.1 % of those replicating).
- *Risk:* a reviewer will say "the field's real solution is to not decide at n=60; you built a
  gate to fix a problem you created by deciding too early." §4 concedes this and fixes it.

#### D7 — how the evaluation budget is allocated → **CONTRADICTED**

This is the row where we are furthest from the state of the art, and where our own pre-registration
already promised better.

- **DGM** [2505.22954] runs a cascade: 10 tasks (functionality) → 50 tasks (performance) → full
  benchmark, and says so explicitly: "we evaluate the coding agent on more tasks when we are more
  confident that it is a relatively strong performer."
- **AlphaEvolve** [2506.13131] names the mechanism: "**Evaluation cascade (hypothesis testing):** the
  user can specify ensembles of test cases of increasing difficulty, such that new solutions are
  evaluated on the next stage only if they achieve sufficiently promising results in all earlier
  stages."
- **MIPROv2** [2406.11695] uses "a stochastic mini-batch evaluation function for learning a surrogate
  model of our objective", and notes that "its use of minibatching allows it to explore many more
  parameter options" at low budget.

**Our implementation:** every candidate receives the same 60 episodes; there is no screen, no
early exit, no reallocation. The pre-registered Stage 3 (500-episode confirmation for the top-2
rejected candidates and every naive winner) never ran; the single replication attempt stopped at
≈45/200. **Verdict: CONTRADICTED.** Both systems that thought about budget allocation use a cascade,
and our own plan promised "budget-constrained sequential certification"
(`plan/EXPERIMENT_PLAN.md` §2 item 3). This is the cheapest high-value fix in §4.

#### D8 — what the meta-level may edit → **UNEVIDENCED for us; the literature is split, and the split is informative**

- **Gödel Agent** [2410.04444] is maximally permissive: "Self-reference means the property of a
  system that can analyze and modify its own code, **including the parts responsible for the
  analysis and modification processes**."
- **DGM** [2505.22954] is explicitly bounded. "Self-improvement ... involves modifying the design of
  an agent's own components (i.e., its own code, **which does not include the open-ended exploration
  process** described in the next paragraph)." And in the appendix: "In this version of the DGM, the
  open-ended exploration process described in Section 3 is kept fixed ... **This design choice was
  made due to limited computational budget.** ... since the open-ended exploration loop itself is
  implemented in code, it can in principle be edited and improved by a coding agent."
- **SICA** [2504.15228] sits in between: the meta-agent is chosen *from the archive*, so the
  improver improves, but it is still the same kind of object (a coding agent), not an arbitrary
  rewrite of the procedure.
- **STOP** [2310.02304] shows the failure mode of the permissive end: "We first attempted to describe
  budgetary instructions in the seed improver prompt, but ... this led to the removal of such
  instructions and **attempts at reward-hacking in later iterations**."

**Our implementation:** nothing is editable; the vocabulary is compiled in. **Verdict: UNEVIDENCED.**
DGM's bounded choice is the closest precedent and it is justified by compute, not by statistics —
which means our "no meta-level" is defensible as a *scope* decision but cannot be sold as a
contribution. Note also that the strongest empirical argument for keeping the meta-level bounded is
STOP's: the moment the improver could edit its own constraints, it removed them.

#### D9 — how a meta-edit is accepted → **UNEVIDENCED, and the column is completely empty**

Every paper that has a meta-level accepts meta-edits by the same downstream signal as any other
change, with no separate validation:

- DGM: "we empirically validate self-modifications against a benchmark".
- SICA: the utility function, used "only ... to pick the next meta agent".
- STOP: the meta-utility, evaluated on downstream tasks.
- Gödel Agent: the task reward.

No paper reports a held-out test of a meta-edit, a significance test on one, or a rollback protocol
beyond "revert if performance drops". DGM's own limitation — "Since the DGM relies on empirical
evidence of improvement, it may get stuck in a local optimum" — and its objective-hacking appendix
are the closest thing to a critique.

**Our implementation:** no meta-edit exists, so nothing is accepted. **Verdict: UNEVIDENCED.** This
is the emptiest cell in the matrix and therefore the largest opportunity *if* an instance can be
built — but an opportunity is not evidence, and we have no instance.

#### D10 — when the loop stops → **SUPPORTED as a budget stop, UNEVIDENCED as a designed rule**

Fixed budgets or iteration counts are the norm: DGM 80 iterations; SICA 15 iterations at ≈$7k;
AlphaEvolve a fixed compute budget; MIPROv2 20–50 trials; Voyager 160 iterations; SEAL stops when
"subsequent iterations yield diminishing returns".

**Our implementation:** a 30 GPU-hour cap (4.23 used), a pilot cut for capacity, and — in the event —
a stop caused by another tenant saturating the host, at 10 of 13 proposed candidates.
**Verdict: SUPPORTED** that a budget stop is acceptable; **UNEVIDENCED** that we have a *designed*
stopping rule. No paper in the corpus stops on evidence (e.g. a posterior that further search is
worthless), so a principled stopping criterion would itself be novel — but our stop was an accident,
and the report should say so rather than present it as a design.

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
| literature | the operator is where the field's contributions live (D1: 14/15 automate proposal); the two systems with real search policies (DGM's archive/parent selection, AlphaEvolve's MAP-Elites) both report large gains |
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
recover the champion: seed `exec_k=2` (−30.36 pp, p_d≈0.41, MDE80(60)=23.8 → **promotable at n=60**);
seed `exec_k=4` (−23.33 pp, p_d≈0.33, MDE80(60)=21.1 → promotable); seed `prompt2` (−78.33 pp,
p_d=0.82, MDE80(60)=33.3 → promotable). Proposals are the neighbouring settings (`exec_k` 4, 6, 8;
prompt 0/1), applied through the *same* asserted-patch pipeline and evaluated through the *same*
gate; the promoted candidate is then certified on fresh episodes.

**Cost (measured rates: 10.9 s/episode idle, 0.18 GPU-h per 60-episode pilot, 0.61 GPU-h per 200):**
3 seed evaluations (0.55 h) + 6 proposals × 60 (1.1 h) + 2 certifications × 200 (1.2 h) ≈ **2.9
GPU-h**, ≈4 h of wall clock at idle rates, 4–30× more under contention.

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
round**. The comparators: fixed-n=200 for all ten candidates costs 6.1 h, fixed-n=500 costs 15.1 h. So
S2 is 1.35× cheaper than deciding everyone at 200 and 3.4× cheaper than deciding everyone at 500
— and it delivers the winner at 500 rather than at 200. Dropping the 500-episode stage (S2 without it =
3.0 h) makes it 2× cheaper than fixed-n=200.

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
| S1 recovery curriculum (positive control) | 2.9 | ~4 h | gate TP rate; a non-empty improvement result |
| S2 screen → certify | 4.5 | ~6 h | allocation contribution; stage-dependence of the null |
| S3 promotability-aware proposal | 0.5 | ~1 h | C1's scientific claim |
| S5 chained rounds | 1.0 | ~1.5 h | a real loop; measured compounding |
| S7 bounded meta-level | 3.7 | ~5 h | the "recursive" claim, certified |
| **total** | **12.6** | ~17 h | leaves ~13.2 GPU-h of the 25.8 remaining |
| S4 multi-seed (optional) | 6.1 | ~8 h | seed robustness of the model axis |
| S6 mid-tier seed (optional) | 2.0 | ~2.5 h | ceiling robustness |

**Wall clock is the binding constraint, not GPU-hours.** The measured episode cost rose from 10.9 s
(idle) to 42 s (shared) to ≈6 min (saturated) during the sweep; 12.6 GPU-h is ≈17 h at idle rates and could be a week under contention.
Schedule S1 and S2 first — they are the two that convert the paper's null into a result — and treat S7
as the stretch goal it is.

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

---

## Appendix A — audit findings on our own artefacts

Ordered by how much they should worry the authors. Each is checkable in the repo.

| # | finding | evidence | action |
|---|---|---|---|
| A1 | **The n=60 MDE row in `RESULTS.md` §S1 is not reproducible.** `res/power_table.json` has n ∈ {50,100,200,400,500,1000}; recomputing with `code/power_long.py:mde` gives 16.21 pp (published 15.2) at p_d=0.20, 22.94 (20.6) at 0.384, and unattainable (published 9.8) at 0.10. Per-candidate thresholds are correct (H07 19.35 at p_d=0.28; H01 25.48 at n=56, p_d=0.44; H12 33.35 at p_d=0.82). | `res/power_table.json`; `res/stats_H07_crop100.json`; `res/stats_H01_exec2.json`; recomputation in `design/_lit/mde_grid.json` | replace the row with computed values (or delete it); the corrected numbers strengthen the structural claim |
| A2 | **Counts in the report do not match the manifest.** `res/rounds_manifest.json` lists 13 proposed candidates in four rounds; `RESULTS.md` says "ten of the twelve". `RESULTS.md` §S5 says "six families"; its own table lists seven. | manifest vs `RESULTS.md` §S1/§S5 | fix the counts |
| A3 | **The replication evidence is simulated, not measured.** Stage 3 never ran; H10's 200-episode replication stopped at ≈45/200 and is excluded. The "1.1 % replicate" number comes from resampling the measured A/A vector, which is a strong design but is not a measured replication of a promoted candidate. | `RESULTS.md` §S4; `code/naive_fdr.py:102-127` | say "simulated replication under the measured null" everywhere, not "replication" |
| A4 | **The naive rule is replayed in its most favourable form.** It chooses the largest positive delta among candidates all measured against the *same* seed reference; a real naive loop would re-measure against each new parent and could promote a different, worse candidate. | `code/guardrail.py:9-14,64-77` | disclose; the replay's bias favours the naive rule (it gets the best of a common set), so the 41.3 % figure is if anything conservative |
| A5 | **The "power witness" is a harmful effect, not a beneficial one.** H01/H02/H12 show the pilot detects large *negative* effects. Nothing shows it detects a large *positive* effect — which is precisely the missing true-positive rate (S1). | `RESULTS.md` §S3; `res/rounds_manifest.json:witness` (H00 never run) | run S1; until then, phrase the witness as "the pilot is not blind", not "the pilot can certify gains" |
| A6 | **The environment axis does not exist** (D2) although the paper's framing is tri-partite. | `res/candidates.json`; `plan/EXPERIMENT_PLAN.md` §0.1 | drop "tri-partite" or implement one environment-axis candidate |
| A7 | **The single completed model mutation rests on one training seed** (M02_augoff, −3.33 pp). | `code/segment_fit.py`; `res/stats_M02_augoff.json` | S4 (3 seeds) or downgrade the model-axis conclusion to a single-seed observation |
| A8 | **The pilot is contaminated and the champion is stronger on it than on F.** 47/60 = 78.3 % on P vs 382/500 = 76.4 % on F; state 45 is inside the previous phase's selection grid. | `RESULTS.md` §S1/S2; `VALIDATION.md` §1.2 | keep the disclosure (it is conservative); state it in the methods, not only the appendix |
| A9 | **H10's mutation is narrower than its name.** `--oft_clip` clamps normalised dims 0–5 only; the gripper dimension is untouched. The single naive promotion therefore comes from a knob that affects 6 of 7 action dimensions. | `code/rollout_worker.py:393-394` | mention when interpreting H10; it does not change the noise argument |
| A10 | **Budget accounting excludes invalid episodes** (20 deleted after the outage). | `RESULTS.md` §S7; `ADDENDUM2.md` | keep as is; it is disclosed |

None of A1–A10 threatens the certification result. A1 and A3 are the two a reviewer is most likely
to catch, because both are arithmetic/claims that can be checked from the repository.

---

## Appendix B — quote index

Line numbers refer to the stripped full text in `design/_lit/txt/<arXiv-id>.txt` (fetch method in
Appendix C). Every quote in §2 appears here with its source URL.

**DGM — https://arxiv.org/abs/2505.22954**
- L81: "Instead of requiring formal proofs, we empirically validate self-modifications against a benchmark".
- L82: "writes and modifies its own code to become a better coding agent".
- L94: "its own code, which does not include the open-ended exploration process".
- L96: "Parent selection is roughly proportional to each agent's performance score and inversely proportional to the number of its children".
- L97: "proposes the next feature to implement"; "Only agents that compile successfully and retain the ability to edit a given codebase are added to the DGM archive ... All others are discarded."
- L101: "We run the DGM for 80 iterations (generating one new agent per iteration)".
- L106: "we use a staged evaluation strategy ... We first evaluate each coding agent on a set of 10 tasks ... then ... 50 tasks."
- L122: "All agent execution and self-modification processes are conducted within isolated sandboxed environments".
- L4312: "the open-ended exploration process described in Section 3 is kept fixed ... This design choice was made due to limited computational budget."

**SICA — https://arxiv.org/abs/2504.15228**
- L176–177: "SICA takes the best performing agent from the archive ... as the meta-agent, which is instructed to look through the archive, identify an improvement, and implement it."
- L179: "ADAS has a fixed meta-agent, so does not select the meta-agent from the archive".
- L182–196: utility "incorporates ... the normalised benchmark performance score, the wall-clock time ... as well as the dollar cost"; "this numerical score is only used to pick the next meta agent".
- L215: "the main agent may take on the order of one hour to finish one meta-improvement iteration".
- L314: "The API cost of the 15 iteration run was approximately $7,000."
- L440–447: "The cost of settling on a bad idea ... was a lengthy agent editing step followed by an even more expensive run through the benchmarks ... This path dependency may lead to higher variance agent runs".

**Gödel Agent — https://arxiv.org/abs/2410.04444**
- L72: "an automated LLM agent that can freely decide its own routine, modules, and even the way to update them."
- L74: "Self-reference means the property of a system that can analyze and modify its own code, including the parts responsible for the analysis and modification processes."
- L202: error recovery — on error the agent "halts the current sequence and moves on to the next time step".
- L265: "We report the test accuracy and the 95% bootstrap confidence interval on test sets".
- L324: "it occasionally makes erroneous changes, which can result in either terminating unexpectedly (4%) or experiencing temporary performance drops (92%) ... Only in 14% of trials, optimization ultimately failed".

**SEAL — https://arxiv.org/abs/2506.10943**
- L75: "the model generates candidate self-edits (SE) ... applies updates, evaluates performance on a downstream task, and uses the resulting rewards to improve the self-edit generation policy."
- L179: "we sample 5 self-edit generations for each passage".
- L180: "Two iterations suffice for SEAL to overtake GPT-4.1 data; subsequent iterations yield diminishing returns".
- L211–214: "performance on earlier tasks gradually declines as the number of edits increases" (catastrophic forgetting).
- L216: "each self-edit evaluation takes approximately 30–45 seconds".

**STOP — https://arxiv.org/abs/2310.02304**
- L102: "Our seed improvement program simply prompts an LM to generate candidate improvements to an initial solution to a task and returns the best solution given a utility function."
- L348–350: "We first attempted to describe budgetary instructions in the seed improver prompt, but ... this led to the removal of such instructions and attempts at reward-hacking in later iterations."
- L387: "Figure 4 (left) reports mean test û (±1 standard error) across 5 independent STOP runs".
- L624: a two-proportion z-test is used for a *safety* comparison (unsandboxing rates), not for accepting a candidate.
- L630: "the downstream utility function must be defined with care: reward hacking ...".

**AlphaEvolve — https://arxiv.org/abs/2506.13131**
- L150: "Since AlphaEvolve tackles problems with machine-gradeable solutions, the user must provide a mechanism for automatically assessing generated solutions."
- L231: "The proposed diffs in (c) will be applied to the 'current program' ... and the resulting modified program will then be sent to the evaluators."
- L239: "This prompt comprises multiple previously discovered solutions sampled from the program database, as well as system instructions on how to propose changes".
- L273: "Evaluation cascade (hypothesis testing): ... new solutions are evaluated on the next stage only if they achieve sufficiently promising results in all earlier stages."
- L290: "the evolutionary database implements an algorithm that is inspired by a combination of the MAP elites algorithm [...] and island-based population models".
- L341: "run the algorithm, initialized with multiple random seeds using the evaluation cascade".
- L581: results "averaged over three independent runs of AlphaEvolve, initialized with different random seeds".

**MIPROv2 — https://arxiv.org/abs/2406.11695**
- L97: "a stochastic mini-batch evaluation function for learning a surrogate model of our objective".
- L99: "the optimizer proposes new instructions and bootstraps new demonstrations".
- L254: "Optimizers are run for a budget of 20–50 trials with full evaluation on the trainset ... this translates to a larger number of actual optimization trials for optimizers using minibatching".
- L446: "its use of minibatching allows it to explore many more parameter options".

**Absolute Zero — https://arxiv.org/abs/2505.03335**
- L139: "We perform Monte Carlo rollouts of the solver with non-zero temperature and compute the average success rate" (proposer reward).
- L168: "The use of held-out examples discourages overfitting through if-else logic".
- L228: "For computational budget reasons, we fixed ... for all experiments".

**R-Zero — https://arxiv.org/abs/2508.05004**
- L135: "For each question, we obtain answers from the current Solver, determine the pseudo-label via majority vote, and calculate the empirical correctness. A question-answer pair is added to the training set only if its correctness falls within an informative band".
- L143: "The Challenger first generates a candidate pool of questions. To construct the training dataset for the Solver, these questions are filtered based on consistency."
- L148: "All results are reported based on the held-out test sets".

**AI Scientist — https://arxiv.org/abs/2408.06292**
- L121: "The reviews further enable The AI Scientist to select the best ideas for 'publication'".
- L154: "At each iteration, we prompt the language model to generate an interesting new research direction conditional on the existing archive".
- L160: errors are returned to the coding agent to "re-attempt up to four times".
- L196: reviewer output "contains numerical scores (soundness, presentation, contribution, overall, confidence) ... as well as a preliminary binary decision (accept or reject)".
- L240: "Review ensembling (5 reviews) and subsequent meta-aggregation ... can reduce variance."

**Voyager — https://arxiv.org/abs/2305.16291**
- L100: "Voyager attempts to solve progressively harder tasks proposed by the automatic curriculum ... The curriculum is generated by GPT-4".
- L145: "we ask it to act as a critic and inform us whether the program achieves the task".
- L146: "we execute the generated program to obtain environment feedback and execution errors ... which are incorporated into GPT-4's prompt for the next round of code refinement."
- L159: "discovering 63 unique items within 160 prompting iterations".

**Eurekaverse — https://arxiv.org/abs/2411.01775**
- L50: "environments are often naturally represented as code. Thus, we probe whether effective environment curriculum design can be achieved and automated via code generation by large language models."
- L71: "the space of programs that captures different terrain configurations".
- L79: "a simple validity check for maximum height and maximum height difference thresholds to filter out obviously impossible or incorrect terrains".
- L84: "we evaluate each agent on the union of all environments across all iterations, and select the best-performing policy".
- L98–100: "a parkour benchmark suite consisting of 20 diverse parkour tasks"; "Experiments are run over 3 seeds."
- L420: "Soft Selection ... we select the best policy via performance on all generated environments, which tests the policies' generalization".

**DrEureka — https://arxiv.org/abs/2406.01967**
- L58: "leverages LLMs to automate reward design and domain randomization parameter configuration simultaneously".
- L61: "equipped with the best reward candidate".
- L172: "we train policies using 3 random seeds and report average as well as standard deviation across trials and seeds".
- L202: "15 out of the 16 policies resulted in jerky and dangerous behavior".

**RIPT-VLA — https://arxiv.org/abs/2505.17016**
- L74: "we construct uniform batches of non-zero advantage samples, filtering out any group of trajectories with zero-advantage".
- L87: "RIPT-VLA improves QueST ... on all four task suites by 10.9% absolute success rate (SR) on average".
- L508: "We conduct experiments with 3 random seeds and plot the mean and variance".

**WebRL — https://arxiv.org/abs/2411.02337**
- L107: "In each training phase, novel tasks are autonomously generated from unsuccessful attempts in the preceding phase".
- L937: "We conduct four sets of experiments, each utilizing a distinct random seed."
- L939: "the performance of WebRL and DigiRL with curriculum learning (CL) shows a higher standard deviation, which can be attributed to the inherent randomness in task generation."

---

## Appendix C — how the evidence was obtained (reproducible)

1. `design/_lit/lit_fetch.sh` fetched, for each arXiv id, the abstract page title and the HTML full
   text from `https://arxiv.org/html/<id>` (falling back to `https://ar5iv.labs.arxiv.org/html/<id>`).
2. `design/_lit/strip.py` removed scripts/styles/math and tags and wrote one line per block to
   `design/_lit/txt/<id>.txt`.
3. STOP's HTML rendering failed for both sources; its PDF was fetched and converted with
   `pdftotext -layout` instead.
4. Quotes were located by regex search (`design/_lit/probe.py`, pattern groups in
   `design/_lit/pats.txt`) and copied from the matched line. Line numbers in Appendix B are indices
   into those `.txt` files, not page numbers of the published paper.
5. The MDE/window table in §4.1 was recomputed on the host with `code/power_long.py` and saved to
   `design/_lit/mde_grid.json`.

Limits of the method, stated plainly: arXiv HTML is the authors' LaTeX-derived rendering, not the
camera-ready PDF, so wording can differ slightly from the published version; and regex search finds
statements, not absences — the "no paper uses a significance test" claim in F2/D6 is a
searched-and-not-found result over the fetched full texts, not a proof of absence.

---

## Appendix D — unverified or not checked

| item | status |
|---|---|
| Code repositories for Voyager, SEAL, Eurekaverse, DrEureka, RIPT-VLA, Absolute Zero, MIPROv2 | **not found in the fetched text**; the absence of a URL there is not evidence that no code exists |
| Venues / acceptance status of every paper except STOP (COLM 2024, printed in the PDF header) | **not verified**; only arXiv IDs are asserted |
| AlphaEvolve's peer-review status | the fetched text is a white paper; **not verified** as peer-reviewed |
| RoboCat's self-improvement wording | not extracted (supplementary paper; TOC-dominated text); cited at abstract level only |
| Whether any of the 15 papers uses a significance test somewhere in an appendix not matched by the search patterns | **not exhaustively checked**; the claim is "no such gate found by targeted search of the full text" |
| DGM's exact benchmark sizes / SICA's exact benchmark list | not needed for the matrix; not reported here |
| The published OFT 97.1 % figure and its per-suite breakdown | outside this audit; unchanged from `RESULTS.md` |
| Whether `step_10000` / `step_15000` checkpoints still exist for S6 | not checked; `oft/` was partly deleted (ADDENDUM2) |

---

## Appendix E — one-paragraph summary

The loop's design is, in the terms the literature uses, **a fixed proposal set plus a certification
rule**: there is no proposer (D1, contradicted by 14/15 papers), no environment axis (D2, so the
tri-partite claim describes code that does not exist), no allocation policy (D7, contradicted by the
only two systems that thought about it), and no meta-level (D8/D9, where the literature itself is
empty). What is strong is the measurement machinery (D4) and the acceptance rule (D6) — and D6 is
strong *because* it is unprecedented: no self-improving system in the corpus gates a promotion on a
statistical test, which is why the 41.3 %-vs-0.06 % result is new, and why it must be defended from
first principles rather than by citation. The split that survives this evidence is **(b)**: an
improvement operator re-scoped around certifiability (C1), and certification-plus-allocation (C2),
with the "recursive" claim earned by letting the loop edit its own allocation policy under an outer
certification test. The current data support C2 only; C1 has no positive evidence yet, and the one
experiment that would give it a positive control is to invert the sweep's own large negative effects
and see the gate promote a known +30 pp recovery. Until that runs, "0/10 promoted" is ambiguous
between "nothing was there" and "the gate cannot see" — and a reviewer will read it the second way.
