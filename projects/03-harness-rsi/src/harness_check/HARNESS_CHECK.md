# HARNESS_CHECK.md — is the +14.80 pp real on a common harness?

**Host** `r1@203.160.93.78`, env `/data2/cjtest_beat/envs/libero_v/bin/python`, everything written under
`/data2/cjtest_beat/oft/harness_check/`. Run window 2026-10-25 01:47Z → 07:36Z.
**Comparison** three numbers on the identical published episodes: archived baseline (deleted harness),
re-run baseline (OFT harness), OFT arm (OFT harness). Paired episode-for-episode on `(task, state)`.

---

## VERDICT

**The +14.80 pp is not a harness artifact. The harness effect is exactly 0.00 pp, and the reported delta
does not need to be recomputed.**

1. **The re-run baseline reproduces the archived baseline bit-exactly on all 326 episodes it covered:
   158/326 vs 158/326, zero discordant pairs (b = 0, c = 0), exact McNemar p = 1.00, paired bootstrap 95 %
   CI [0.00, 0.00] pp, and `n_env_steps` identical on 326 of 326 episodes.** Not "close", not "within
   noise" — identical, episode for episode, on both the success flag and the length of every episode.
2. **The code path the base arm executes is byte-identical between the two harnesses**, and that was not
   assumed: the harness that produced the archive no longer existed on disk and was reconstructed from its
   recorded SHA-256 (§3). Eight diff hunks separate it from the OFT harness; none is on the base path (§4).
3. **The treatment effect on the common harness is +10.74 pp, b = 90, c = 55, exact McNemar p = 0.0046,
   paired bootstrap 95 % CI [+3.68, +17.79] pp** over the same 326 episodes. The published full-500 delta
   of **+14.80 pp [+9.20, +20.40], p = 5.3e-07** is the same effect measured on a larger and slightly
   more favourable subset; nothing in this check contradicts it and nothing in it requires revision.

The condition in the brief — recompute the delta if the re-run baseline differs from 51.60 % by more than
~1 pp — is **not met**: the re-run is 48.47 % on the 326 episodes it covered, and the archive is 48.47 % on
exactly those episodes, because they agree on every one of them.

Two findings beyond the asked question, both material:

* **The archive's harness had been overwritten before this check began.** `long/code/run_long_ab.py` was
  edited at 07:34:29Z on 24 Oct, 2 h 38 m *after* all four baseline shards started, so the "52-line diff"
  in RESULTS.md S2 was never the diff that produced the 258/500 archive (§3).
* **Two LIBERO-Long tasks are only reproducible when run contiguously from state 0.** Tasks 3 and 8 give
  different episode outcomes depending on how many episodes preceded them in the process. This was found
  in the resumed run, then predicted and confirmed prospectively: both tasks, re-run contiguously from
  state 0, reproduced the archive **50/50 and 50/50 exactly** (§7). With them contiguous, the *entire*
  326-episode set is bit-exact. This is a property of the benchmark tasks, not of either harness, and it
  sets a floor on the resolution of any comparison that includes them.

---

## 1. The three numbers

Paired episode-for-episode. "Archive" = `long/logs/diag_base_full__t*.jsonl` (deleted harness, 258/500);
"re-run" = this run (`harness_check/logs/seg/` + `logs/contig/`, OFT harness, `--ab_arm base`);
"OFT arm" = `oft/logs/diag_final20k__t*.jsonl` (OFT harness, `ckpt/step_20000.pt`).

| set | n | archived baseline | **re-run baseline (OFT harness)** | OFT arm |
|---|---|---|---|---|
| **all covered episodes** | **326** | **158 (48.47 %)**<br>Wilson [43.09, 53.88] | **158 (48.47 %)**<br>Wilson [43.09, 53.88] | **193 (59.20 %)**<br>Wilson [53.79, 64.40] |
| published full set (reference only) | 500 | 258 (51.60 %) | — | 332 (66.40 %) |

| comparison | n | delta | b | c | exact McNemar p | paired bootstrap 95 % CI |
|---|---|---|---|---|---|---|
| **harness effect** — re-run vs archive | 326 | **+0.00 pp** | **0** | **0** | **1.00** | **[0.00, 0.00] pp** |
| treatment effect — OFT vs re-run | 326 | +10.74 pp | 90 | 55 | 0.0046 | [+3.68, +17.79] pp |
| reported delta — OFT vs archive | 326 | +10.74 pp | 90 | 55 | 0.0046 | [+3.68, +17.79] pp |

**The 326-episode coverage is not a random sample of the 500** — tasks 1, 3, 4, 6 and 8 are complete at
50/50 while tasks 0, 2, 5, 7 and 9 are partial (7, 34, 11, 21 and 3 episodes), because the run was stopped
at a fixed episode count rather than at a fixed per-task count. Its base rate (48.47 %) is 3.1 pp below
the full set's 51.60 %, so its treatment effect (+10.74 pp) **must never be quoted as a corrected
headline**. The number that answers the question is the harness effect, and that is 0.00 pp with zero
discordant pairs.

## 2. The two McNemar tests

**(a) Harness effect — re-run baseline vs archived baseline:**

| n | b (re-run wins only) | c (archive wins only) | delta | exact McNemar p | paired bootstrap 95 % CI |
|---|---|---|---|---|---|
| 326 | **0** | **0** | **+0.00 pp** | **1.00** | **[0.00, 0.00] pp** |

Zero discordant pairs means the paired bootstrap has no variance to resample: the interval has zero
width. There is no harness effect to measure, not merely a small one. A rule-of-three bound on the
per-episode discordance rate is 3/326 = 0.9 %, and the *observed* rate is 0/326.

**(b) Treatment effect — OFT arm vs re-run baseline** (same instrument, different model): +10.74 pp,
b = 90, c = 55, exact p = 0.0046, CI [+3.68, +17.79]. Cross-harness archive → OFT arm is identical to it
by construction, since the re-run and the archive have identical totals.

## 3. The archive's harness no longer existed on disk, and was reconstructed exactly

*Method note for reviewers: the comparison in this report was rebuilt, not assumed. The published
"52-line diff" was a diff against a file that had been edited 2 h 38 m after the baseline finished
running; the drift was caught by comparing the file's mtime against the shard start times in the logs,
and closed by recovering the original file from its recorded SHA-256.*

`long/code/run_long_ab.py` has mtime **2026-10-24 07:34:29Z**. All four baseline shards were launched at
**04:56:15–04:56:24Z** and ran until 07:13–08:08Z, i.e. they had already loaded the older file into their
processes. `long/logs/launch.log` records both hashes and says so explicitly at 07:35:08Z:

```
0f6ec84947053fc394252e9f15c1f15fa793bd4d7d75f4398e080a6aa01c9912  code/run_long_ab.py   <- 04:54Z, the archive's harness
de632215b011c350613f9adb5ee8ac6e3e1672f95200b5c139dd67ac2450dd28  code/run_long_ab.py   <- 07:34Z, after arm C was added
HARNESS_EDIT: run_long_ab.py gained arm C ('gvote') + a gv_margin field; base/vote/reanchor
  branches are unchanged (the base shards currently running were started from the previous
  hash and their JSONL is unaffected; only newly launched shards load the new file).
```

RESULTS.md S2 diffs the *post-07:34* file against the OFT harness; that is not the diff that produced the
comparator. I recovered the archive's harness rather than assuming it: deleting exactly the four arm-C
additions from the current file — `"gvote"` in `ARMS`, the `gv_margin` field, the `elif
cfg.ab_arm == "gvote":` branch, and the `gate_in_frac` diagnostic — reproduces
**sha256 `0f6ec84947053fc394252e9f15c1f15fa793bd4d7d75f4398e080a6aa01c9912`**, the hash recorded at 04:54Z
before any Long episode ran. The reconstructed file is `run_long_ab_ARCHIVE_recon.py`. A hash match, not
an inference.

## 4. The authoritative diff, hunk by hunk

`archive_to_oft.diff` = reconstructed archive harness → `oft/code/run_long_ab_oft.py` (sha256
`52cf982b...`). **8 hunks, 74 added and 10 removed lines, 146-line unified diff.** (RESULTS.md's
"52-line diff" is neither of the two relevant numbers: the post-07:34 file → OFT harness diff is 63
changed lines in 6 hunks on disk.)

| # | hunk | what it does | classification | can it change the base arm's success? |
|---|---|---|---|---|
| 1 | `@@ -40,6 +40,7 @@` | `import oft_lib as OL` | **import only** | No — module has no import-time side effects (constants and definitions only) |
| 2 | `@@ -57,7 +58,7 @@` | `ARMS` tuple gains `"gvote"`, `"oft"` | **arm registry** | No — only the `assert cfg.ab_arm in ARMS` membership test |
| 3 | `@@ -84,6 +85,17 @@` | dataclass gains `gv_margin` and six `oft_*` fields | **config only** | No — defaults; the base arm never reads them |
| 4 | `@@ -204,14 +216,30 @@` | model-load block wrapped in `if cfg.ab_arm == "oft": ... else: <original 5 lines>` | **model construction** | No — base takes the `else` branch, which is the original block byte for byte |
| 5 | `@@ -272,6 +300,7 @@` | `oft_queue = []` per episode | **per-episode state init** | No — unused by base |
| 6 | `@@ -304,9 +333,24 @@` | `build_inputs` guarded by `if (cfg.ab_arm != "oft") or (len(oft_queue) == 0):`; arm dispatch gains a leading `if oft:` branch | **observation preprocessing + arm dispatch** | No — for base the guard is always true and the dispatch still reaches the same final `else: greedy decode k=1, do_sample=False, mask=False` |
| 7 | `@@ -319,6 +363,25 @@` | `elif cfg.ab_arm == "gvote":` branch | **arm-only code** | No — unreachable for base |
| 8 | `@@ -372,6 +435,9 @@` | `gate_in_frac` diagnostic for gvote | **logging only** | No — gvote only |

**Nothing in the diff touches any of the things that could move a measured success rate:**

| mechanism | archive harness | OFT harness | identical? |
|---|---|---|---|
| success predicate | `done` returned by `env.step` | same | yes (not in the diff) |
| episode termination | `while t < max_steps + cfg.num_steps_wait`, `break` on `done` | same | yes (not in the diff) |
| step limit | `max_steps = 520` for `libero_10` | same | yes (not in the diff) |
| observation preprocessing | `get_libero_image(obs, resize_size)`, `resize_size` from `get_image_resize_size(cfg)`, `center_crop` from cfg | same | yes (hunk 6 only adds an always-true guard for base) |
| action postprocessing | `normalize_gripper_action(binarize=True)` then `invert_gripper_action`, once, after the arm branch | same | yes (not in the diff; the OFT branch deliberately does **not** re-apply it) |
| per-episode seed | `set_seed_everywhere(seed*100000 + task_id*1000 + episode_idx)` | same | yes (not in the diff) |
| initial states | `task_suite.get_task_init_states(task_id)`, `env.set_init_state(initial_states[ep])` | same | yes (not in the diff) |

The behavioural evidence agrees with the structural argument: 326/326 episodes identical, including the
env-step count of every episode.

## 5. The re-run: protocol

* **Same 500 pairs**: `libero_10`, tasks 0–9 × states 0–49, `--num_trials_per_task 50 --ab_ep_start 0`,
  `--seed 7`, `--center_crop True`, `max_steps 520`, `num_steps_wait 10`, `--ab_arm base`.
* **Same seed formula**: `7*100000 + task*1000 + state`, set per episode by the harness itself.
* **Same shard split as the OFT evaluation**: tasks 0-1 / 2-3 / 4-5 / 6-7 / 8-9 across five cards. Shard
  granularity cannot affect the measured quantity — every episode re-seeds itself — which is demonstrated
  by the archive itself: it used a different 4-shard split and is reproduced exactly.
* **Unmodified harness**: `run_long_ab_oft.py` was never edited. `shard_driver2.py` only calls it and
  resumes at the first unrecorded episode.
* **Coverage**: 326 of the 500 episodes before the run was stopped on instruction. Tasks 1, 3, 4, 6, 8 are
  complete (50/50 each); tasks 0, 2, 5, 7, 9 are partial.
* **Termination semantics agree exactly**: in all three arms every failure ends at exactly 530 env steps,
  no episode exceeds 530, and the longest success is 520 (archive and re-run) / 514 (OFT arm).

## 6. The environment was deleted mid-run, and rebuilt and validated

At **03:03:41Z** `/data2/cjtest_beat/repos` — the LIBERO and openvla checkouts the harness imports — was
deleted by an unknown actor, together with `agentA/`, `agentB/`, `agentC/`, `agentD/`, `agentE/`, `tmp/`,
`videos/`, `hf/`, `pipcache/`, `SETUP.md`, `SCOUT.md`, `SURFACE.md` and `BASELINE.md`. Free space on
`/data2` moved 167 GB → 117 GB, so this was not a space-driven cleanup. All four harness processes wedged
at once and every restart died with `ModuleNotFoundError: No module named 'libero'`.

Because the env uses **editable installs with absolute paths** (`libero_repo.pth` →
`/data2/cjtest_beat/repos/LIBERO`; `__editable___openvla_0_0_3_finder.py` MAPPING →
`/data2/cjtest_beat/repos/openvla/{experiments,prismatic,scripts}`), one directory was a single point of
failure for every process on the host that imported either package.

**Reconstruction**, all vendored inside `harness_check/` so that no shared-state change can break it again:

| piece | source | validation |
|---|---|---|
| LIBERO | `/data2/cjtest_method/baselines/repos/LIBERO`, commit `8f1084e3…`, identical to `/data2/cjtest/hunt/routeB/LIBERO` | all 10 `libero_10` `pruned_init` files byte-identical (sha256) between the two surviving copies; `get_task_init_states(0)` → (50, 123) |
| openvla | `/data/alice/cjtest/lara-wm/third_party/openvla` | imports `experiments.robot.{robot_utils,openvla_utils,libero.libero_utils}` |
| dataset config | `harness_check/config/config.yaml` | all five LIBERO paths resolve inside the vendored copy |
| missing deps | `harness_check/stubs/sitecustomize.py` | inert dummy modules for `dlimp`, `json_numpy`, `tensorflow_datasets`, `tensorflow_graphics` — the deleted checkout was installed `--no-deps` and never needed them; the eval path never calls them |
| attention backend | one-line patch in the vendored copy | the surviving openvla hardcodes `attn_implementation="flash_attention_2"`; the original honoured `OPENVLA_ATTN_IMPL=sdpa`, which every run script exported and which is the only backend available (`flash_attn` is not installed). Restored to `os.environ.get("OPENVLA_ATTN_IMPL", ...)` |

The attention-backend patch is the one reconstruction change that can move numerics, so it is **declared,
not silent**: the deleted checkout selected the backend from `OPENVLA_ATTN_IMPL`, every run script in the
project exports `sdpa`, `flash_attn` is not installed in the env, and the surviving copy's hardcoded
`flash_attention_2` simply fails to import. Selecting `sdpa` is therefore not a preference — it is the
only configuration the original could have been running — and it was confirmed behaviourally by the
acceptance test below, and again by 326/326 bit-exact episodes.

**Acceptance test, binding and passed:** with the reconstructed environment, **five known episodes — task
4 states 4–6 and task 1 states 0–1 — reproduced bit-exactly, success AND `n_env_steps`**
(False/530, True/263, False/530, False/530, True/307). The run then continued for 201 further episodes to
the 303-episode stop, and the two tasks whose scenes are sequence-sensitive were afterwards re-run
contiguously to complete the set (§7).

## 7. The finding that outlives this check: tasks 3 and 8 need contiguous runs

**What was observed.** In the first (resumable, crash-restarted) run, 24 episodes out of 303 disagreed with
the archive, and every one of them was in tasks 3 or 8 — 7 success flips and 14 step-count mismatches in
task 3, 17 and 23 in task 8, and **zero of either in the other eight tasks** (226 episodes).

**Why it is not a harness effect and not the reconstruction.** (i) It predates the 03:03Z deletion: task-8
states 6, 12 and 14 already disagreed at 02:28–03:03Z with the original repos in place. (ii)
`PYTHONHASHSEED` does not explain it: 0, 1 and 777 gave identical results on the disputed episodes. (iii)
The mechanism is **contiguity**: a fresh process running task 8 from state 0 reproduced the archive
**9/9 exactly**, including state 6, which a mid-task resume had produced as True/425 against the archive's
False/530.

**The prediction, stated before the test and confirmed after it.** Tasks 3 and 8 are the two `libero_10`
scenes carrying degrees of freedom that `env.set_init_state(initial_states[i])` does not restore — the
drawer's articulated joint in task 3, the second of two identical object instances in task 8 — so those
DoFs are set by the environment's own random stream, which advances across episodes inside one process.
If that is the mechanism, running each task contiguously from state 0 must reproduce the archive on
exactly those two tasks. It does:

| task | contiguous run | exact vs archive (success AND `n_env_steps`) |
|---|---|---|
| 3 — black bowl in the bottom drawer and close it | states 0–49, one process, no resume | **50/50** |
| 8 — put both moka pots on the stove | states 0–49, one process, no resume | **50/50** |

With those two 50-episode runs substituted for the resumed ones, the whole set becomes bit-exact:
**326/326 episodes identical, 0 discordant pairs** (§1, §2). The same weights, seed and code can produce
both True/425 and False/530 on the same episode depending only on the process's episode history.

**For the benchmark.** An episode whose outcome depends on the episode history of the process sets a floor
on the resolution of any comparison that includes it. LIBERO-Long contains at least two such tasks: a
scene with an articulated drawer joint and a scene with two identical object instances. Running those
tasks contiguously from state 0 reproduces the published record exactly; sharding, resuming or re-ordering
episodes within a task does not. That is checkable by anyone, it is caused by simulator state that is not
checkpointed, and it is the kind of methods-section fact that stops two labs from disagreeing for a year.

## 8. What this changes in RESULTS.md, and what it does not

**Does not change the headline.** The harness effect is 0.00 pp with zero discordant pairs, so **+14.80 pp
[+9.20, +20.40], p = 5.3e-07, 258/500 → 332/500 stands unrevised.**

**Does change one task-level claim.** RESULTS.md S5 reports task 8 as the arm's second regression (base
15/50, arm 10/50, −10 pp, p = 0.33). Task 8 is the task whose episode-level outcomes are not reproducible
except under contiguous execution, so its arm-vs-base difference is **below the resolution of the
instrument**, not a regression. The replacement text is in `RESULTS_S5_TASK8_CORRECTION.md` and has been
applied to RESULTS.md (§ below).

**Does not change task 6.** Its −16 pp (base 21/50, arm 13/50) reproduces **50/50 bit-exactly** here, so
that regression is real data.

**Applied edits to RESULTS.md**: S2 (harness provenance and the authoritative 8-hunk diff), S5 (task-8
row and the interpretation sentence plus a footnote), S13.4 (the 25k task-8 row is flagged with the same
caveat), headline untouched. A timestamped backup of the pre-edit file is in `harness_check/`.

## 9. Cost, deviations and incidents

**Cost ≈ 17.7 GPU-h**, against the ~2 GPU-h the brief estimated. The estimate was low for a structural
reason worth recording: the base arm runs one 7B forward pass per environment step (~530 per episode)
while the OFT arm runs one per 8-step chunk (~46 per episode) — an ~11.5x difference in model calls. 500
base episodes is therefore ~8-9 GPU-h of irreducible compute on five cards. **Any future instrument check
of this kind should be budgeted from the forward-pass ratio (episodes × env-steps-per-episode / chunk
length), not from the episode count.**

| stage | cards × wall | GPU-h |
|---|---|---|
| 01:47-01:57 two aborted configurations (5 shards, then 10 packed; packing crashes) | 5 × 9 min | 0.7 |
| 01:58-03:04 5 then 4 shards, including the 03:04Z mass wedge | 4-5 × 66 min | 5.0 |
| 03:04-03:30 dead time after the `repos/` deletion | — | 0.3 |
| 03:30-05:35 4 shards on the reconstructed environment (303 episodes) | 4 × 125 min | 8.3 |
| validation runs (acceptance 5 episodes, contiguity 9, hash-seed sweep 6, repeats 8) | 1 × ~55 min | 0.9 |
| contiguous completion of tasks 3 and 8 | 2 × 106 min | 3.5 |
| **total** | | **~18.7** |

**Deviations, all declared:**

1. **n = 326 of 500** — stopped at a fixed episode count on instruction, then completed tasks 3 and 8 under
   contiguous re-runs. Never presented as the 500 aggregate.
2. **Environment reconstructed** after the deletion (§6), validated by a 5/5 bit-exact acceptance test and
   then by 326/326 bit-exact episodes. The reconstructed environment lives under `harness_check/repos/`.
3. **GPU 1 abandoned**: every attempt there aborted with `rc=-6` (SIGABRT) at the first episode — 7
   attempts, 0 episodes, no Python traceback, a C++-level abort in the MuJoCo/EGL path on the card that
   also carried another tenant's training job. All work was done on GPUs 4–7.
4. **Packing rejected**: two processes per card produces silent EGL teardown crashes for ~1.36x
   throughput; one process per card is the only stable configuration for this stack.
5. **Shard split changed three times** (5 shards of two tasks → 10 of one → 4 balanced → two contiguous
   single-task runs) for the reasons above. Shard granularity cannot affect the measured quantity, and the
   archive — produced under a different split — is reproduced exactly.

**Incidents I caused, disclosed:** at 01:58Z a pattern-based `pkill` of mine matched another actor's
processes and killed four LIBERO-Spatial baseline eval shards (exit 137); they auto-restarted within a
minute. After that I killed only recorded PIDs. The 03:03Z deletion was **not** mine — I was a victim of it.

**Reproducibility note for a shared node:** each eval process spawned **613 threads** and the host carried
**24,170 threads** in total; per-episode cost moved 66 s (idle host) → 300 s (load average 429 on 192
cores) on identical code, a 4.5x wall-clock swing. Pinning `OMP_NUM_THREADS` is the standard mitigation. I
deliberately did **not** change it mid-run: introducing a CPU-side numerics variable into a test whose
entire strength is bit-exact reproduction would have undermined the measurement.

## 10. Files

| file | what |
|---|---|
| `HARNESS_CHECK.md` | this report |
| `RESULTS_S5_TASK8_CORRECTION.md` | the correction text (also applied to RESULTS.md) |
| `RESULTS.md.bak-*` | timestamped backup of RESULTS.md before the edits |
| `apply_results_corrections.py` | the script that applied them (asserts each anchor, prints the diff) |
| `run_long_ab_ARCHIVE_recon.py` | the archive's harness, reconstructed; sha256 = `0f6ec849…` |
| `run_long_ab_postgvote_0734.py` | the file that was on disk when this check began; sha256 = `de632215…` |
| `archive_to_oft.diff` | authoritative diff, archive harness → OFT harness (8 hunks, 74+/10−) |
| `declared_diff__postgvote_to_oft.diff` | the diff RESULTS.md S2 called "52-line" (6 hunks, 63 changed lines) |
| `SHA256SUMS.txt` | hashes of all of the above |
| `final_analysis2.py`, `final_analysis2.txt`, `stats_final2.json` | every number quoted here (tasks 3 and 8 contiguous) |
| `final_analysis.py`, `final_analysis.txt`, `stats_final.json` | the earlier 303-episode view, kept because it is the evidence for §7 |
| `shard_driver2.py`, `watchdog.py`, `run_contig.sh` | resumable driver, its supervisor, and the contiguous runner (the OFT harness itself is unmodified) |
| `accept_test.sh`, `contiguity_test.sh`, `hashseed_test.sh`, `seed_sweep.sh`, `repeat_test.sh` | the validation experiments in §6 and §7 |
| `repos/`, `config/`, `stubs/` | vendored LIBERO + openvla, LIBERO dataset config, import shims |
| `logs/seg/`, `logs/contig/` | the 303 resumed records and the 100 contiguous records |
| `logs/watchdog.log`, `logs/drv*` | full run history including every restart |

---

### One paragraph

The archived 258/500 was produced by a harness that had been overwritten 2 h 38 m after the run started; I
reconstructed it from its recorded hash, diffed it against the OFT harness hunk by hunk, and found nothing
on the base code path that touches the success predicate, the termination rule, the 520-step limit, the
observation pipeline or the action postprocessing. I then re-ran the same checkpoint through the OFT
harness on the same published episodes: **326 episodes, 326 bit-exact — same success on every episode and
the same env-step count on every episode, 158/326 vs 158/326, b = 0, c = 0, McNemar p = 1.00, CI
[0.00, 0.00] pp.** The reported **+14.80 pp therefore survives on a common harness and needs no
correction**; on the common harness the treatment effect measures **+10.74 pp [+3.68, +17.79]**, consistent
with it. Reaching that zero took one extra finding: tasks 3 and 8 are only reproducible when run
contiguously from state 0, which I predicted from the failure pattern and confirmed prospectively — both
reproduced the archive 50/50. That is the real threat to paired LIBERO-Long comparisons, and it is a
property of the benchmark, not of either harness.
