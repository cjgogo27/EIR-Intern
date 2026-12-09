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
- L76: "The Gödel machine ... proposed a theoretical alternative ... proving that most changes are net beneficial is impossible in practice" (paraphrase of the surrounding text; the verbatim claim used is L81).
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
- L290: "the evolutionary database implements an algorithm that is inspired by a combination of the MAP elites algorithm and island-based population models".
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
rule**: there is no proposer (D1, contradicted by 13/15 papers), no environment axis (D2, so the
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