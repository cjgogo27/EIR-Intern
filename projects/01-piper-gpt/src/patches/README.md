# guava-patches

Runnable patches for the `hdacnw/guava-release` checkout. Each patch verifies every
anchor against the pristine file **before** writing anything, backs up each file it
touches, refuses to apply twice, and syntax-checks the result.

Verified against HEAD `8eeed908bef4fb63c8bfc7c4e2fa2f5684eb067f`.

---

## `eval-base-url.patch.py` — let the evaluation path use a custom hosted endpoint

### The gap
`guava/scripts/collect_release.py` (data collection) accepts `--base-url` / `--api-key-env`
through `guava/llm/provider_settings.add_provider_arguments`, so any OpenAI-compatible
teacher endpoint works for collection.

The **evaluation** path does not:

| File | Problem |
|---|---|
| `guava/inference/benchmark_engine.py:271` | `--backend` is limited to `local/openrouter/openai/nvidia`; there is no `--base-url` |
| `guava/inference/remote_eval_client.py:11-12` | `endpoint, key_env, _ = DEFAULTS[backend]` — the endpoint comes from a hard-coded table and cannot be overridden from the command line |
| `guava/inference/study_protocols.py:39` | `episode_command()` never emits an endpoint override |
| `guava/inference/run_study.py:28` | the user-facing launcher has no `--base-url` |

Consequence: the teacher (GPT-6 Astra on `https://api.jucodex.com`) cannot be run as the
P6 evaluation baseline — only models hosted on OpenRouter / OpenAI / NVIDIA can.

### The fix
Adds `--base-url` and `--api-key-env`, threaded
`run_study.py -> study_protocols.episode_command -> benchmark_engine.py -> RemoteEvalClient`.
Defaults are `None`, i.e. **existing behaviour is byte-for-byte unchanged**.

### Apply
```bash
python3 guava-patches/eval-base-url.patch.py /path/to/guava-release
python3 guava-patches/eval-base-url.patch.py /path/to/guava-release --dry-run   # check only
```
Backups land next to each file as `*.pre-baseurl-patch`.

### Use
```bash
export OPENROUTER_API_KEY=<the 51-char key, ending ...EZtH>
.venv-eval/bin/python -m guava.inference.run_study \
  --provider openrouter --models gpt-6-astra \
  --base-url https://api.jucodex.com/v1 \
  --api-key-env OPENROUTER_API_KEY \
  --episodes 30 --seed 42 --output runs/gpt6-base
```
`--base-url` **must include the trailing `/v1`**; the provider appends only
`/chat/completions`.

### Verified behaviour
- all 8 anchors matched on the pristine tree; dry run reports them
- patched output passes `py_compile`
- re-running refuses cleanly with `expected exactly 1 occurrence ... found 0` and the note
  *"it looks like this patch was already applied"*
- `RemoteEvalClient('openrouter','gpt-6-astra', base_url='https://api.jucodex.com/v1', api_key_env='OPENROUTER_API_KEY')`
  builds a provider with `base_url=https://api.jucodex.com/v1`, `model=gpt-6-astra`
- `RemoteEvalClient('openrouter','openai/gpt-5.4')` still resolves to
  `https://openrouter.ai/api/v1` (unchanged)
- `episode_command(..., base_url=..., api_key_env=...)` emits
  `--base-url https://api.jucodex.com/v1 --api-key-env OPENROUTER_API_KEY`;
  omitting them emits neither

### Not covered
`guava/llm/providers/openai_compat.py:25-26` strips `temperature` only when the hostname is
exactly `openrouter.ai`. A custom endpoint therefore receives `temperature`. Measured
behaviour of `gpt-6-astra` on `api.jucodex.com` is that it **accepts** `temperature`
(HTTP 200), so no change is required — but if a future endpoint rejects it, widen that
condition to a configurable provider allow-set.

---

## `piper-integration.patch.py` — AgileX PiPER single arm instead of Franka Panda

### What it does
Executable form of `PIPER/APPLY.md`. Switches the simulated robot from a 7-DoF
Franka Panda + Franka Hand to a **6-DoF AgileX PiPER + parallel jaw gripper
(0-70 mm)**, using the verified MJCF/URDF assets, while leaving the harness,
scoring predicates, perturbation machinery and data formats untouched.

### Apply
```bash
python3 guava-patches/piper-integration.patch.py /path/to/guava-release \
        --assets /data/alice/cjtest/guava/PIPER
python3 guava-patches/piper-integration.patch.py /path/to/guava-release --dry-run
```
It copies `MJCF/`, `piper_assets/`, `robosuite_piper/` into `<repo>/piper/`,
writes `guava/sim/controllers/piper_joint_ctrl.json`, edits 21 source files,
backs each up as `*.pre-piper-patch`, refuses to apply twice, and compile-checks
the result. It does **not** touch `third_party/robosuite`.

### The 28 edits
| Area | Change |
|---|---|
| `guava/sim/env.py` | `_current_joints` 7 -> 6; `build_action` docstring 8 -> 7 elements |
| `guava/config.py` | 7-element Panda joint limits/rest/home -> **6-element PiPER** values; `tcp_offset` comment |
| `guava/robot/arm.py` | `_move_to_joints` `.reshape(7)` -> `.reshape(6)` |
| `guava/robot/ik/ik_pose.py` | add `from pathlib import Path`; official PiPER URDF (with a clear `FileNotFoundError`); resolve the 6 arm joints and the tool link **by name**; `joints[:7]` -> `joints[:6]` |
| `guava/tools/tools.py` | gripper occupancy percentage denominator `0.08` -> `0.07` (+ docstring) |
| `guava/sim/tasks/__init__.py` | put `<repo>/piper` on `sys.path` and import `robosuite_piper` (optional; narrowed `ModuleNotFoundError` guard) |
| `guava/sim/tasks/*.py` (15) | `panda_joint_ctrl.json` -> `piper_joint_ctrl.json` |
| new | `guava/sim/controllers/piper_joint_ctrl.json` |

### Deliberately NOT changed (the earlier handover docs were wrong here)
| Location | Why it stays |
|---|---|
| `env.py:88-89` body names `fixed_mount0_base` / `gripper0_right_eef` | generated by robosuite's naming scheme; **measured present** for PiPER (body ids 17 / 14) |
| `arm.py:207-208` `gripper_qpos() * 2.0` | correct for PiPER: measured `jaw_gap == 2 x stroke` exactly, 0 -> 70.000 mm |
| `arm.py:138-144` `align_down()` | correct: `eef_axes_in_gripper_base == I`, and 6 random configs give approach error 0.000000 deg |
| `scripts/filter_trajectories.py:77` `gripper_width_outside_0_100` | that field is a tool-argument percentage (0-100); it has nothing to do with gripper stroke |

### Verified on the control machine
- dry run: **28 edits, all anchors unique**
- apply: 21 files edited, **all compile**; re-apply refuses with
  `expected 1 occurrence, found 0` + *"this patch looks like it was already applied"*
- with `robosuite` stubbed, the patched tree imports: `<repo>/piper` lands on
  `sys.path`, `robosuite_piper` loads, `Piper` + `PiperGripper` are exported,
  all 15 task factories still register, every task points at an **existing**
  `piper_joint_ctrl.json`, and `RobotConfig` exposes 6-wide
  `joint_lower/joint_upper/joint_rest/home_joints`
- two bugs found and fixed during that verification: a missing
  `from pathlib import Path` (a runtime `NameError` that `py_compile` cannot
  catch) and `piper/` not being importable without an explicit `sys.path` entry

### Still requires a real simulator (not verifiable here)
1. build a PiPER env end to end (`CanInBin(robots=["Piper"])` + `env.reset()`)
2. one IK solve, confirming the 6-joint result tracks a target to < 1e-6 m
3. keep grasp targets at **table height z <= 0.15 m** — outside that the tool
   cannot point straight down (PiPER reachability grid in `PIPER/REQUIREMENTS.md`)

> Measured PiPER reference values: table-height (z=0.05 m) horizontal reach
> `r_p99 = 0.6178 m`; jaw travel `0..0.070 m`; `k = 0.6178/0.855 = 0.712`
> relative to Panda; home pose `[0.000002, 1.357943, -0.692505, 0.000009, 0.992562, -1.687728]`.

---

### Update: the PiPER self-collision fix (verified end-to-end)

The PiPER arm's simplified `*_collision` boxes **interpenetrate at the home pose**
(`base_link<->link1` by 6.0 mm, `link3<->link5` by 1.9 mm).  MuJoCo resists
penetration with constraint forces that grow with the commanded torque, so the
affected joints are effectively **pinned**:

| configuration | joint-tracking max\|err\| |
|---|---|
| self-collision active (upstream assets) | **0.4243 rad** |
| self-collision suppressed | **0.0013 rad** |

Raising the actuator torque limits 30x changed nothing (the constraint force
scales too), which is why this looked like a gain/torque problem at first.

The fix lives in the asset `robosuite_piper/piper_robot.py`
(`_disable_self_collision()` zeros `contype`/`conaffinity` on the arm's own geoms,
leaving the gripper and the arm-vs-world collisions intact).  The patch copies
that asset into `<repo>/piper/`, and refuses to run if the asset lacks the fix.

Two traps worth recording:
* an XML `<contact><exclude/></contact>` pair removes the contacts (ncon 27 -> 21)
  **but does not restore tracking** — only the `contype`/`conaffinity` route works;
* mutating `geom_contype` **after** `env.reset()` is wiped by the recompile, so the
  filter must be applied at model-construction time.

Verified end-to-end after the fix:
```
joint tracking   : max|err| = 0.0013 rad                     (target < 0.02)
EEF placement    : mean 0.00071 m, max 0.00112 m over 6 targets (target < 0.005)
action_dim       : 7                                         (was 8 = Panda 7+1)
```
A thorough alternative remains open: refit every `*_collision` box to its true
mesh AABB, or set `armature` from the real rotor inertia (0.05 -> 1.0 measurably
improved joints 3/4/5 but was not the root cause).

---

## `align-downward-cap.sh` — clamp `align(position="top")` to the robot's straight-down reach

Measured closed-loop on the PiPER, the tool can only be held **straight down** for
table heights `z <= ~0.15 m`; at `z >= 0.20 m` the commanded point is missed by
tens of millimetres **without any error being raised** (the upstream prompt tells
the model to use `large` clearance when carrying a big object, which on the PiPER
means a silent ~6 cm miss):

| clearance | target z | no cap | with cap |
|---|---|---|---|
| small  (0.05) | 0.15 m |  0.98 mm |  0.98 mm |
| medium (0.08) | 0.18 m | 16.57 mm |  0.99 mm (clamped) |
| large  (0.15) | 0.25 m | **59.37 mm** | 0.99 mm (clamped) |

The script adds `RobotConfig.max_downward_z` (defaults to `0.15` when
`GUAVA_ROBOT=Piper`, `None` otherwise, so the Panda is unaffected) and makes
`tools.align()` clamp the target and **report** it via `clamped_z` in its JSON
return, so the model can see the adjustment instead of receiving a silently
wrong-but-"successful" result.

```bash
bash guava-patches/align-downward-cap.sh     # run inside the checkout
```
Known limitation: capping the top hover at 0.15 m reduces the clearance available
for lifting *over* tall obstacles.  This is the conservative trade (a small loss of
overhead margin instead of a 6 cm silent miss) and should be revisited once real
tasks run -- e.g. derive the cap from the target object's height.

---

## Update 2: two defects fixed after external audit

**A. `_disable_self_collision()` was over-broad.** The first implementation zeroed
`contype`/`conaffinity` on *every* arm geom, which also removed **arm-vs-table** and
**arm-vs-object** contacts — the arm could pass through the world, contrary to what
the comment claimed.  Fixed with MuJoCo bitmask filtering: arm geoms get the private
`contype=4, conaffinity=1`, so arm-vs-arm never collides (`(4&1)|(4&1)=0`) while
arm-vs-world still does (world collision geoms use `contype=1`).
Verified: arm-self contacts `6 -> 0`, **arm-world contacts `157` across 64 swept
configurations**, joint tracking still `0.0013 rad`.

**B. `arm.move()` could not drive the PiPER at all.** Every Cartesian displacement
>2 cm produced an error *exactly equal to the command* (the arm did not move).  The
joint controller gains had been copied from the Panda and were self-contradictory
(`kp=1500` clipped by `kp_limits=[0,1400]`), leaving a sticky equilibrium:
`qvel -> 1.7e-08` with `ctrl = 4.5 N.m` against an 80 N.m limit.  Measured sweep:

| kp | kp_limits | resid(+0.30 rad) | resid(+0.54 rad) |
|---|---|---|---|
| 1500 | [0,1400] | -0.0154 | **-0.0906** |
| 4000 | [0,4000] | -0.0078 | **-0.0078** |

With `kp=4000, kp_limits=[0,4000]` (kd/kv unchanged) the production tool layer
`move()` reaches **0.6 mm worst case** over seven displacements.

**Measured reachable workspace after the gain fix** (tool straight down, relative to
the home TCP): vertical **-0.06 .. +0.04 m**, horizontal **0 .. +0.20 m**.
This is the number any task layout must satisfy; `can_in_bin`'s can currently sits
0.74 m above that band, which is why grasping still fails.

The patch now **refuses to run** if the asset lacks `_disable_self_collision()` or if
`kp < 4000`/`kp_limits[1] < 4000`, so a stale asset cannot silently regress either fix.

---

## `move-failure-feedback.patch.py` — make `arm.move()` report whether it landed

`RobotArm.move()` used to return the literal `"success"` without ever checking the
achieved pose, so an **out-of-reach target silently "succeeded"** (measured: the TCP
stopped **471 mm** short while the tool reported success).  Episodes then failed with
`diagnostics=[]` and no way to tell a good move from a bad one.

The patch adds `RobotConfig.move_error_tolerance_m` (default 5 mm), verifies the
achieved TCP against the request after every `move()`, records
`arm.last_move_ok` / `arm.last_move_error_m`, and has the `move` tool return

```json
{"move": "success", "landed": true,  "error_m": 0.00057}
{"move": "success", "landed": false, "error_m": 0.20271, "warning": "target not reached ..."}
```

It is purely additive — the plain return value stays `"success"` so the action schema
and existing callers are unchanged.

```bash
python3 guava-patches/move-failure-feedback.patch.py /path/to/guava-release
```

---

## Update 3 (final): the patch now replays from clean upstream to a verified tree

Earlier revisions of `piper-integration.patch.py` applied PiPER-specific values
**globally**, which silently broke the Franka Panda baseline.  Measured on
`can_in_bin`: an upstream tree scored **3/3**, the globally-PiPER tree **0/2**, and
the robot-aware tree **3/3** again.  The root cause was `RobotConfig.tcp_offset`
being hardcoded to the PiPER value `[0, 0, -0.097]` (Panda needs `[0, 0, 0]`),
plus six similar global substitutions: the IK solver/URDF, `joints[:6]`,
the joint arrays, the per-task controller config, the joint-buffer sizes, and the
PiPER-only placement-zone adaptation.

All of those are now selected from the same `GUAVA_ROBOT` switch that picks the
robot class.  Because anchor-based edits drifted repeatedly during development,
the corrected files ship as a reviewed bundle rather than as fragile string edits:

```
guava-patches/assets/robot_aware.tgz   50,522 B   sha256 bc4dfe89f98cd9ddee40c0c812a33d7f5271f0fbc3fbb360b00355ca4040c624
  guava/config.py  guava/robot/arm.py  guava/sim/env.py  guava/robot/ik/ik_pose.py
  guava/tools/tools.py  guava/sim/randomization.py  guava/sim/tasks/*.py   (24 files)
```

`piper-integration.patch.py` (20,655 B, sha256 `627dcae192e77294…`) applies its
string edits, then unpacks that bundle (with a path-traversal check) and **refuses
to run if the bundle is missing**.

Verification performed:

| test | result |
|---|---|
| clean `git HEAD` -> replay patch -> diff against the verified tree | **0 differing lines / 23 files** |
| robot-aware markers after replay | `tcp_offset` 1, joint arrays 6, IK 2, controllers 15/15, dynamic DoF 1/2 |
| Panda functional (from-clean tree) | `dof 7, action_dim 8, tcp [0,0,0], home 7`, controller = `panda_joint_ctrl.json` |
| **Panda `can_in_bin` episode (from-clean tree)** | **2/2 success, final_reward 1.000, 7-8 turns** |
| PiPER (unchanged) | joint tracking `0.0005 rad`, `tcp_offset [0,0,-0.097]`, `max_downward_z 0.15` |

Panda also keeps its stock table-centred object/bin sampling, so the existing
baseline dataset remains valid; the reach-driven layout adaptation applies only
when `GUAVA_ROBOT=Piper`.
