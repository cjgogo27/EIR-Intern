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

## 0. Three findings that should change what the paper says

These are the results of the audit that matter beyond the matrix; the evidence is in §2 and §3.

**F1 — there is no proposer and no meta-level in the code.** `grep -ril propos code scripts` returns
nothing; `grep -ril meta code scripts` returns only an unrelated `metadata` hit in
`code/oft_data_rsi.py`. The loop is a **frozen, human-authored candidate registry**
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