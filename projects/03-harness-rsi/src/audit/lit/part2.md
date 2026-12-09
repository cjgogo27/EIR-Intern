---

## 2. Step 2 — the literature, and the D1–D10 × papers matrix

### 2.1 Corpus

Fifteen papers, chosen for (i) explicit self-improvement / self-evolution / RSI mechanisms, (ii)
embodied or robotic settings, (iii) availability of code as stated in the paper, and (iv) the
strongest general-agent loops. Four supplementary papers are cited in the prose but not in the
matrix (`WebRL` is in the matrix; `iRe-VLA`, `TextGrad`, `Agent Workflow Memory`, `RoboCat` are
supplementary).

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
| D1 proposal | 0 | 13 | 2 | automating proposal is the field's defining move; a frozen list is an ablation, not a loop |
| D2 space | 14 | 0 | 1 | every axis we claim is already edited somewhere; **the joint tri-partite loop is edited by nobody** |
| D3 count | 11 | 0 | 4 | 3–4 per round is unremarkable and fine |
| D4 validation | 11 | 0 | 4 | our mechanical validation is at or above the field's standard |
| D5 pilot/seed | 6 | 5 | 4 | single seed is the outlier; pairing is unprecedented but also unopposed |
| D6 acceptance | 0 | 0 | 15 | **nobody gates on a significance test; the mechanisms are structural, LLM-judged, argmax, or reward** |
| D7 allocation | 0 | 4 | 11 | **the two strongest systems cascade; we are uniform** |
| D8 meta-edit | 1 | 4 | 10 | self-reference is rare and bounded; DGM explicitly refuses to evolve its search process |
| D9 meta acceptance | 0 | 0 | 15 | **completely empty: no paper validates a meta-edit separately** |
| D10 stop | 7 | 0 | 8 | budget/iteration stops are standard; nobody stops on evidence |

Two rows are the audit's payload: **D6 and D9 are empty columns**, and **D7 is a column where we are
on the wrong side of the only two papers that thought about it**.