# Route E -- honest structured feedback + bounded recovery

Frozen inputs: HEAD `8eeed908bef4fb63c8bfc7c4e2fa2f5684eb067f`, robosuite
`3318cd767039a3bad0514b50f08e89e4cad1b1a7`, shared harness
`/home/eir/cjfrank/piper_rsi/measure.py` (sha256 `c48b45a0...f098419`, byte-identical
in `agent_E/`).  All work in `/home/eir/cjfrank/piper_rsi/agent_E/`, one GPU
(index 0).

Deliverables in `out/`:

| file | what |
|---|---|
| `verifier.py` | the importable verifier module + CLI (`--demo`, `--check-log`, `--version`) |
| `demo_cases.py` | the synthetic case fixtures (imported by `verifier.py --demo`) |
| `run_metrics.py` | recovery on/off measurement through the SHARED `measure.py` |
| `metrics.json` | harness results, off (two ways) vs on, same scenes |
| `demo_verdicts.json` | full structured verdicts for every synthetic case |
| `demo/case_logs/*.jsonl`, `metrics_logs/*.jsonl` | trajectory logs (incl. hidden actions) |
| `diff.patch` | additive patch against the frozen tree |

## 0. Scope and non-claims

* **NOT claimed: RPent provides reusable single-arm PiPER low-level control.**
  Nothing from RPent (or any VLA stack) was installed or used.  The only borrowed
  idea is the *shape* of the problem -- report a structured per-call verdict with a
  machine-readable failure reason -- and it is re-derived here from this repo.
* No control implementation was modified.  `diff.patch` is additive only; every
  frozen source file still hashes to the value in `BASELINE_MANIFEST.txt` (see S10).
* Thresholds were not relaxed anywhere: the plan gate stays 5 mm / 2 deg in
  `measure.py`, and the verifier's own constants are separate and listed in S1.
* No single-run success is claimed as a result.  The dynamic stage is a 20-target
  sweep and the recovery experiment is a paired off/on comparison on the same
  20 scenes.
* Memory was frozen during evaluation (S7).

## 1. The verifier contract (exact)

`from verifier import Verifier, VResult, assert_agree`
`V = Verifier(env, arm, log_path=..., recovery=False, move_call=None)`

Every primitive call returns **one** `VResult` and appends **one** JSONL record:

```
seq              1-based call index within the Verifier
ts               wall clock (s)
primitive        "move" | "align" | "grasp" | "release" | "close_gripper"
                 | "home_pose" | "verify_hold" | "hidden:<name>"
hidden           true for diagnostic/non-task actions (still logged)
attempt          1-based attempt index; recovery raises it
recovery         whether the recovery switch was ON for this call
requested        dict  -- what the caller asked for
achieved         dict  -- what the physics did (eef, pad centre, pad gap, contacts,
                 residual_mm, target_dz_m, gripper_dz_m, follow_ratio,
                 relative_stability_m, ...)
landed           bool | null   (null = not a pose primitive)
timeout          bool | null
grasp_confirmed  bool | null   (null = not a grasp-family primitive)
failure_reason   machine-readable enum, or null when clean
detail           dict  -- evidence (control fields, resolved gripper anatomy,
                 stability samples, ...)
```

Primitives: `move(pos, quat=None)`, `align(pos, quat=None, name=None)`,
`align_down()`, `home_pose()`, `grasp(target, lift_m=.045, fault_inject=None)`,
`verify_hold(target, lift_m=.03)`, `close_gripper()`, `release(target=None)`,
`hidden(name, ...)`, `dump(path)`.

`failure_reason` enum (all values, machine-readable, asserted against this list):

```
ik_reject  not_landed  track_timeout  contact_blocked  align_not_reached
target_displaced_during_approach
grasp_no_bilateral_contact  grasp_pads_self_contact  grasp_wrong_object
grasp_target_not_contacted  grasp_no_signed_rise  grasp_partial_follow
grasp_relative_slip  grasp_not_closed
release_not_opened  release_object_still_held
recovery_budget_exhausted  verifier_error
```

### Verifier-owned constants (not control thresholds)

| constant | value | meaning |
|---|---|---|
| `MIN_RISE_M` | 0.010 | target body must rise >= 10 mm to count as grasped |
| `MIN_GRIPPER_RISE_M` | 0.005 | and the gripper must actually have lifted |
| `MIN_FOLLOW_RATIO` | 0.50 | target rise / gripper rise |
| `STAB_TOL_M` | 0.008 | max drift of (target - pad centre) during the lift |
| `STABILITY_SAMPLES` x `STABILITY_SETTLE_STEPS` | 5 x 5 sim steps | the "over time" part |
| `RELEASE_MIN_OPEN_M` | 0.005 | pads must open this much for a release |
| `EMPTY_CLOSE_GAP_M` | 0.004 | jaw gap at which the PiPER jaws physically meet |
| `RECOVERY_MAX_RETRIES_PER_CALL` | 2 | <= 3 attempts per primitive call |
| `RECOVERY_MAX_RETRIES_PER_EPISODE` | 6 | <= 6 extra attempts per episode |

### align semantics

`align` has **no** separate notion of "aligned".  It is aligned **iff the pose
primitive landed**.  When it did not, `landed=false` and `achieved.residual_mm`
carries the real measured miss (C2 below: 48.983 mm for a gate-accepted target,
404.793 mm for a refused one).  A rejected IK candidate never reports a small
residual as if it had moved.

### grasp semantics -- all five conditions are required

`grasp_confirmed=true` only if, on measured state:

1. **Bound target identity** -- the caller names the target; both pads must contact
   that body (or one of its descendants).  A different body is
   `grasp_wrong_object`, regardless of how real the grasp is (C4).
2. **Both pads on the same target** -- `grasp_no_bilateral_contact` /
   `grasp_pads_self_contact` otherwise (C3).
3. **Signed rise of the target** -- `achieved.target_dz_m >= 10 mm`, measured on the
   *target body*, not on the gripper (C5: gripper +49.7 mm, target +0.000002 mm).
4. **Relative-pose stability over time** -- max |rel - rel0| over 5 sampled
   instants <= 8 mm.
5. **Release** -- the separate `release()` primitive must show the pads opened and
   the target no longer carried.

Gripper closure alone is never enough: `close_gripper()` returns
`grasp_confirmed=false` **by contract**, and the route's own `arm.grasp()` returning
`"grasped"` does not change the verdict (C4, C5, C7 all had
`arm_grasp_status="grasped"` and were refused).

## 2. How agents A/B/C/D call it

```python
import sys
sys.path.insert(0, "/home/eir/cjfrank/piper_rsi/agent_E/out")
from verifier import Verifier

# env, arm are YOUR route's RoboEnv / RobotArm (or your own equivalent).
# `move_call` lets you hand the verifier YOUR pose primitive, so the same contract
# applies to every route without touching your controller.
V = Verifier(env, arm,
             log_path="/tmp/<route>_trajectory.jsonl",   # every call, incl. hidden
             recovery=False,                              # OFF by default
             move_call=None)                              # None -> arm.move

r = V.move([0.22, 0.00, 0.10])          # or V.align(...)
if not r.landed:
    print(r.failure_reason, r.achieved["residual_mm"])   # e.g. track_timeout 32.9

g = V.grasp("can")                       # bind the OBJECT, not a pose
if not g.grasp_confirmed:
    print(g.failure_reason, g.achieved["pad_contact_bodies"])

V.release("can")                         # includes the release check
print(V.results[-1].to_text())           # human text; JSON is in the same record

# optional: prove text and JSON agree for a whole run
from verifier import check_log
assert check_log("/tmp/<route>_trajectory.jsonl")["agree"]
```

CLI:

```bash
cd /home/eir/cjfrank/piper_rsi/agent_E
MUJOCO_GL=egl .venv-eval/bin/python -B out/verifier.py --demo --seed 0 \
    --out out/demo_verdicts.json --log out/demo/demo.jsonl
MUJOCO_GL=egl .venv-eval/bin/python -B out/verifier.py --check-log <log.jsonl>
MUJOCO_GL=egl .venv-eval/bin/python -B out/run_metrics.py --seed 0 --targets 20 \
    --static --out out/metrics.json --logdir out/metrics_logs
```

## 3. Name resolution -- no hardcoded index anywhere

Resolved from the live MuJoCo model, at `Verifier` construction, and reported in
every grasp record under `detail.gripper_parts`:

```
finger_joint_names  ["gripper0_right_finger_joint1", "gripper0_right_finger_joint2"]
finger_body_names   ["gripper0_right_link7", "gripper0_right_link8"]   (via jnt_bodyid)
pad_geom_names      ["gripper0_right_link7_pad_collision",
                     "gripper0_right_link8_pad_collision"]              (geoms on those bodies)
finger_ranges       [[0.0, 0.035], [-0.035, 0.0]]
open_sign           [1.0, -1.0]
eef body            "gripper0_right_eef"                                 (suffix "*eef")
robot namespace     {"gripper0", "robot0", "fixed"}                      (ancestor prefixes)
resolved_by         "name"
```

Two consequences that matter on this robot:

* **Jaw gap.**  `RobotArm.gripper_width()` is `2 * qpos[finger_joint1]`.  On the
  PiPER the two finger joints are *antagonistic* (ranges `[0,+0.035]` and
  `[-0.035,0]`), so that expression goes **negative** once the jaws close past the
  ~2.5 mm rest gap (measured `-0.00537 m` in an early probe).  The verifier computes
  `sum(open_sign_i * q_i)`, i.e. `q1 - q2` here, which is positive and linear
  (measured 2.50 mm closed -> 68.23 mm open, matching the documented 2.5/67.5 mm).
* **Pad centre.**  The jaw centre is the mean of the two pad *geom* positions, not
  of the finger *body* origins (those sit ~38 mm away along the tool axis and are
  NOT the TCP).  Every record carries `pad_center_offset_from_eef_m` so the
  convention is visible.

## 4. Synthetic cases on real sim states (positive AND negative)

Real MuJoCo scene, real contacts/masses/friction, the route's real primitives.
Scripted fixture = *where the can and the bin sit* (`set_joint_qpos`), exactly as a
unit test sets up its fixture; nothing about the controller, the gate or the
thresholds is touched, and the verifier reads physics state only.

`out/demo_verdicts.json`, two independent runs (a, b) gave **identical** numbers.

| case | scenario | route said | verifier verdict | key evidence |
|---|---|---|---|---|
| **C1** align_ok | reachable align in clear space | `success` | `landed=true`, reason `ok` | residual 0.071 mm |
| **C2a** align short | harness grid target `grid3` (gate-accepted) | `move_short` | `landed=false`, `align_not_reached` | residual **48.983 mm**, `timeout=true` |
| **C2b** align far | target 35 cm out / 25 cm up | `ik_rejected:no_orientation_passed_gate` | `landed=false`, `ik_reject` | residual 404.793 mm |
| **C3** pads on each other | empty jaw, can+bin parked away | `closed` | `grasp_confirmed=false`, **`grasp_pads_self_contact`** | gap 67.704 -> **2.562 mm**, both pads clean, `pads_closed_on_each_other=true` |
| **C4** wrong object | can centred under the jaws, but the primitive was called with **`bin_root`** bound | `grasped` | `grasp_confirmed=false`, **`grasp_wrong_object`** | `pad_contact_bodies=[["can_main"],["can_main"]]`, `both_pads=true`, `identity_ok=false`, gap 49.565 mm |
| **C5** grasped then slips | verified closure, then the jaw is physically opened to ~55 mm mid-hold while a 50 mm can is held | `grasped` | `grasp_confirmed=false`, **`grasp_no_signed_rise`** | `target_dz=0.000002 m` vs `gripper_dz=0.049708 m`, `follow_ratio=0.0`, stability 49.7 mm |
| **C6** true success | can centred under the jaws, bound to `can_main` | `grasped` | **`grasp_confirmed=true`**, reason `ok` | both pads on `can_main`, `target_dz=49.678 mm`, `gripper_dz=49.683 mm`, `follow_ratio=0.9999`, stability **2.163 mm** (tol 8 mm); re-check after 20 mm more lift: confirmed, stability 0.883 mm; `release`: opened 49.540 -> 67.500 mm, `still_held=false`, target moved -0.009 mm during the retract |
| **C7** blocked stall | both pads bite the **bound** bin wall (identity + bilateral contact PASS) but the 17 kg fixture does not rise | `grasped` | `grasp_confirmed=false`, **`grasp_no_signed_rise`** | `identity_ok=true`, `both_pads=true`, `target_dz=0.000059 m`, `gripper_dz=0.028954 m`, `follow_ratio=0.002` |

C7 is the case the auditor's objection is about: "the gripper stalled, so it must be
holding something".  Here the pads really are on the requested object and the object
really did stop the jaws -- and the verdict is still **not** a grasp, because the
object did not follow.

### 4.1 Verbatim records (one per family)

```
[V seq=1] grasp attempt=1 hidden=false recovery=false landed=unknown timeout=unknown grasp_confirmed=false reason=grasp_wrong_object
  requested={"lift_m": 0.03, "min_rise_m": 0.01, "stab_tol_m": 0.008, "target": "bin_root", ...}
  achieved={"arm_grasp_status": "grasped", "both_pads": true, "identity_ok": false,
            "pad_contact_bodies": [["can_main"], ["can_main"]],
            "non_target_contact_bodies": ["can_main"], "pad_gap_after_m": 0.049565, ...}
json={...}                      <- the canonical record, see S5
```

```
[V seq=1] align attempt=1 hidden=false recovery=false landed=false timeout=true grasp_confirmed=unknown reason=align_not_reached
  requested={"target_pos_m": [0.269644, 0.037997, 0.05017], "target_quat_wxyz": null, "name": "grid3"}
  achieved={"arm_status": "move_short", "residual_mm": 48.983, ...}
```

## 5. Text and JSON AGREE -- and it is re-provable offline

`VResult.to_dict()` is the **single source of truth**.  `to_json()` and
`to_text()` are two renderings of that one dict: `to_text()` prints the verdict
tokens from it and then appends the canonical JSON verbatim after `json=`.

`assert_agree(res)`:
1. re-parses the JSON tail out of the text and asserts it equals `to_dict()`;
2. asserts the text contains `landed=<tri>`, `timeout=<tri>`,
   `grasp_confirmed=<tri>` matching the dict;
3. asserts the text contains `reason=<failure_reason or ok>`;
4. asserts the reason is a member of the published enum.

`assert_agree` is called inside `Verifier._emit()` for **every** record, so a
disagreeing record cannot be produced at all.  The JSONL log additionally stores the
rendered text as `_text`, so a third party can re-derive and re-check:

```
$ .venv-eval/bin/python -B out/verifier.py --check-log out/demo/case_logs/case06_can_in_bin.jsonl
{"records": 4, "disagreements": [], "agree": true, "reason_histogram": {"ok": 4}}
```

Result over every log produced for this report (7 case logs + 2 metrics logs,
**67 records**): `agree = true`, `disagreements = []` in every file.

## 6. Trajectory log -- hidden actions are recorded

Example (`out/demo/case_logs/case06_can_in_bin.jsonl`, C6 true success):

```
seq 1  grasp        hidden=false  attempt=1  reason=ok     <- the primitive call
seq 2  hidden:open_fingers  hidden=true              <- pre-open (changes physics)
seq 3  verify_hold  hidden=true                      <- second hold re-verification
seq 4  release      hidden=false  attempt=1  reason=ok
```

`hidden:*` records exist for `open_fingers`, `fault_inject`,
`recovery_reissue_move`, `recovery_reopen_and_reseat`.  They are ordinary records:
same schema, same text/JSON agreement, same log.  A reader can therefore see the
pre-open, the fault injection and every recovery attempt that changed the physics.

## 7. Recovery: a separate switch, a fixed budget, and the measurement

* **Switch**: `Verifier(..., recovery=False)` -- **OFF by default**.  Nothing else in
  the module changes behaviour when it is off.
* **Fixed budget** (stated, enforced, logged):
  `RECOVERY_MAX_RETRIES_PER_CALL = 2` (so at most 3 attempts for one primitive) and
  `RECOVERY_MAX_RETRIES_PER_EPISODE = 6` (so at most 6 extra attempts per episode).
* **What recovery does**: re-issues the *same* target through the route's *own*
  primitive from the *current measured state*, or (for a grasp) pre-opens and
  re-seats on the same commanded pose.  It never changes a target, never relaxes a
  tolerance, never bypasses the IK gate, and every attempt is a separate logged
  record with `attempt > 1`.
* **Memory**: no experience/memory is written from any result.  `memory_frozen=True`
  is recorded in every demo record.  No task-specific rule was tuned on any
  held-out task; the 8 held-out tasks were not run at all.

### 7.1 Method

`out/run_metrics.py` keeps **all** metric code and every threshold inside
`/home/eir/cjfrank/piper_rsi/measure.py` and only chooses which pose primitive
`arm.move` is:

| arm | what `arm.move` is |
|---|---|
| `off_plain` | the untouched `RobotArm.move` (== the frozen baseline) |
| `off_verified` | `Verifier(recovery=False).move` |
| `on_verified` | `Verifier(recovery=True).move` |

### 7.2 Results (seed 0, 20 targets, tol 5 mm / 2 deg, same scenes)

Static-stage fidelity check first: `{"reachable_n":30,"reachable_accepted":30,
"unreachable_n":3,"unreachable_correctly_refused":3}` -- the frozen baseline.

| arm | landed_rate | err p50 | err p95 | err max | timeout_rate | sim steps |
|---|---|---|---|---|---|---|
| `off_plain`  | 0.50 | 5.403 | 44.762 | 44.762 | 0.50 | -- |
| `off_verified` | 0.50 | 5.403 | 44.762 | 44.762 | 0.50 | 1591 |
| `on_verified`  | **0.50** | 5.404 | 44.792 | 44.792 | 0.50 | 2250 |

* `off_plain` reproduces **Baseline O exactly** (0.50 / 5.403 / 44.762 / 0.50).
* `neutrality_check.off_plain_equals_off_verified = true`, `scene_identical = true`,
  **0 field differences across all 20 rows**.  Wrapping the pose primitive in the
  verifier with recovery OFF changes nothing, so the `on` column differs only
  because of recovery.
* Recovery **did not help**: `not_landed_to_landed = []`, `landed_to_not_landed = []`,
  all 20 targets kept their landed status.  Per-target `|err|` deltas: 5 targets
  slightly smaller, 11 slightly larger, 4 identical; the largest change is
  grid19 33.666 -> 35.441 mm and grid9 3.591 -> 2.513 mm.  The failure/clean split
  (10 clean at <= 5 mm, 2 in 5-10 mm, 8 real misses) is unchanged.
* Cost: 1591 -> 2250 sim steps (**+41 %**) for zero benefit.  The 6-retry episode
  budget was exhausted, so only the first three failures (grid0, grid3, grid6) were
  retried twice each; the remaining seven failures were left alone.  That is the
  stated budget behaving as specified.

### 7.3 Honest interpretation

The dominant failure in Baseline O is that the joint-position servo stops inside its
step budget with a 0.036-0.160 rad residual.  Re-issuing the *same* Cartesian target
through the *same* servo from the current measured joints does not change that: the
retry consumes another full step budget and stops in the same place.  Recovery, as
specified here (bounded, no threshold change, no new control authority), is therefore
**not a fix** for this failure mode on this harness.  A fix has to change the control
layer (route C/D) or the IK candidate set (route A/B); the verifier's job is to make
that measurable, not to fake it.

## 8. What failed, and what is unknown

### 8.1 Failed / had to be redone

1. **Recovery does not help.**  See S7.  `landed_rate` is 0.50 with the switch on
   and 0.50 with it off; no target flipped; +41 % sim steps.  Reported as a negative
   result, not massaged into a positive one.
2. **The first C7 fixture was wrong and gave a misleading verdict.**  I centred the
   bin wall by its `geom_pos`, but a wall *mesh's* origin is a corner, not its
   centre (measured offset 2.5 mm), and the bin settles a further ~5 mm as it lands.
   Result: only one pad bit the wall, and the verdict was
   `grasp_no_bilateral_contact` instead of `grasp_no_signed_rise`.  Fixed by reading
   each wall's own MuJoCo `geom_aabb` and centring in a 4-iteration closed loop
   (residual reported in the case record).  Two full runs now agree exactly.
   *This is a fixture bug, not a verifier bug* -- but it is exactly the kind of
   silent geometry error the structured verdict made visible.
3. **A Cartesian-chain approach to the can knocked it ~90 mm out of place.**  Moving
   the open jaw to a point above the can with `arm.move()` does not follow the
   Cartesian straight line: joint-space interpolation sweeps the open fingers through
   the object.  Solving that is route B's job, so the demo cases instead place the
   can at a scripted fixture position where the *route's own* primitive can reach it
   (C6 proves that grasp is real: 49.7 mm rise with 0.9999 follow ratio).
4. **`RobotArm.grasp_diagnostics()` was not usable as a verifier.**  On this model it
   returned `reason='pads_contact_different_objects'` and `grasp_confirmed=false`
   even in states where the pad contacts were only robot-side bodies, and it hardcodes
   `d.body_xpos[12]` plus the pad geom names.  I did not patch it (it is another
   route's control code); the verifier implements its own name-resolved pipeline.

### 8.2 Unknown / not established

* **Recovery with a larger budget is untested.**  The budget is fixed at 2/call and
  6/episode by design; I deliberately did not tune it against the harness, because
  that would be tuning on the evaluation set.
* **`grasp_relative_slip` was never triggered by real physics.**  Both slip-shaped
  cases (C5, C7) surfaced as `grasp_no_signed_rise` -- correct, but the stability
  criterion's discriminating case was not reproduced here.  It is exercised and
  reported (`relative_stability_m` in every grasp record: 2.163 mm on success,
  49.709 mm on the C5 slip), but I have no real-physics example where stability alone
  is the deciding reason.
* **`EMPTY_CLOSE_GAP_M = 0.004` is a heuristic.**  If the jaws close on an object
  thinner than ~4 mm that registers *no* pad contact at all, the verifier would say
  `grasp_pads_self_contact`.  Not reachable on this task (the can is 50 mm) but it is
  a stated ambiguity, not a hidden one.
* **Contact evidence is a sample, not a trace.**  `grasp_confirmed` is evaluated on
  the contact list at the closure instant plus the lift samples.  A contact that
  exists only between two sim steps would be missed.  Not observed.
* **The harness' `landed` does not implement the documented hold.**
  `measure.run_dynamic(..., hold_s)` accepts `hold_s` and never uses it, so the
  "held for 0.2 s" requirement in its docstring is not enforced for ANY route.  This
  is true of the frozen harness for every route equally, so the comparison in S7 is
  still fair, but `landed` here means "within 5 mm at the end of the move", nothing
  more.  I did not change the shared harness.
* **Scope.**  One task (`can_in_bin`), one seed, one robot (PiPER), one GPU.  No
  held-out task was run; no threshold was tuned; the verifier's own constants are
  fixed choices listed in S1, not values fitted to any data.
* **Thresholds are choices, not truths.**  Text/JSON agreement is *proven*; the
  numeric adequacy of 10 mm rise / 8 mm stability is not.  They are published so
  anyone can disagree with them explicitly.

## 9. Bugs found in the frozen code (reported, NOT patched)

I did not modify any control implementation.  These are recorded because they either
mislead a caller or make a verifier unsound if reused as-is:

1. **`RobotArm.gripper_width()` is wrong on the PiPER.**  It returns
   `2 * qpos[finger_joint1]`; the two finger joints are antagonistic
   (`[0,+0.035]` and `[-0.035,0]`), so it goes **negative** once the jaws close past
   the 2.5 mm rest gap (measured `-0.00537 m`).  `tools._gripper_state_text()` divides
   it by 0.070 and reports a negative percentage to the model.
   *Correct measure*: `q1 - q2` (2.500 mm closed, 68.231 mm open, linear).
2. **`RobotArm.grasp_diagnostics()` indexes by literal number.**
   `d.body_xpos[12]` is used as "right_hand".  On the current model index 12 happens
   to be `robot0_right_hand`, so it is accidentally right -- and wrong on any other
   robot.  The two pad geoms are also hardcoded by name.
3. **`grasp_diagnostics()` reports a misleading reason.**  Its `pad_bodies` filter
   drops every `gripper0*`/`robot0*` body, so when the pads touch only robot-side
   geometry both lists are empty and it emits
   `pads_contact_different_objects`, which is not what happened.
4. **`tools.align()` returns no landing information at all.**  It returns
   `{"center":..., "extents":...}`; a caller cannot tell that the alignment missed by
   49 mm (C2a).  This is the specific gap the `align` contract in S1 closes.
5. **`guava/sim/env.py` has duplicated definitions** of `_FINGER_CTRL_IDX`,
   `_apply_finger_target` and `step` (a merge artifact).  The second `step` wins and
   drives `rob.control()` + `sim.step()` directly, bypassing `_pre_action` -- so the
   `_install_finger_override()` hook is inert on the actual step path.  Harmless
   today (the duplicate also re-asserts the finger targets) but a real hazard.
6. **The shared harness ignores `hold_s`** (see 8.2).

## 10. Frozen-file integrity

Every frozen source file is byte-identical to `BASELINE_MANIFEST.txt`; only new files
were added.  Checked by re-hashing in `agent_E/`:

```
UNCHANGED  guava/robot/arm.py            UNCHANGED  guava/sim/tasks/can_in_bin.py
UNCHANGED  guava/robot/ik/ik_pose.py     UNCHANGED  guava/tools/tools.py
UNCHANGED  guava/sim/env.py              UNCHANGED  guava/collection/trajectory.py
UNCHANGED  guava/config.py
measure.py  c48b45a0867aa02cea79a5eb12c7c35d0d47b48de3c422b5aebacde57f098419
            == /home/eir/cjfrank/piper_rsi/measure.py  (byte-identical)
```

Sweeping the whole tree against the manifest: **zero modified frozen files.**

Artifact hashes (sha256):

```
01b0e10fb9718f5c402cec5acdf988c7ded8375af36dd91a297dd6a383ad19e3  out/verifier.py
dcebf75eca7a961dd4fecaa694cf8474b2b0532ed3c45a0b959aa99e325af850  out/demo_cases.py
a7f28f19e98a1885022f7fcef6c836a9e1b7be6097f3d7a11c8ddaca0d4ee6b0  out/run_metrics.py
ce04a03b1ac4b22fffb0c1b1dd85c717d7f0d6495f8cc3027cceafb070752abf  out/diff.patch
3a93c33627627ef755b73e4d64517fdb07eb53eb8caf10d06e72a1243eed647d  out/metrics.json
c1340617cd58eff16a77283e54d57060c956446450440e89c0a9e5ee65d3167b  out/demo_verdicts.json
```

## 11. Reproduce

```bash
cd /home/eir/cjfrank/piper_rsi/agent_E
# synthetic cases (7 cases, ~50 s, deterministic across runs)
MUJOCO_GL=egl .venv-eval/bin/python -B out/verifier.py --demo --seed 0 \
    --out out/demo_verdicts.json --log out/demo/demo.jsonl
# recovery off (two ways) vs on, through the SHARED harness (~6 min)
MUJOCO_GL=egl .venv-eval/bin/python -B out/run_metrics.py --seed 0 --targets 20 \
    --static --out out/metrics.json --logdir out/metrics_logs
# re-prove text/JSON agreement for any log
MUJOCO_GL=egl .venv-eval/bin/python -B out/verifier.py --check-log \
    out/metrics_logs/dynamic_on_verified.jsonl
```

Environment: Python 3.11.17 (`.venv-eval`), robosuite `3318cd76`, PiPER MJCF from
`piper/`, `MUJOCO_GL=egl`, GPU 0 only.

## 12. One-paragraph summary

The verifier turns every primitive call into one structured record whose text and
JSON are provably the same verdict, resolves all gripper anatomy by name, refuses to
call a closure a grasp, and propagates real residuals instead of "aligned".  On seven
real-sim synthetic cases it produced exactly the intended verdicts, including the
four the task demanded (pads on each other, wrong object between the pads, grasped
then slipped, true success) plus two align negatives and one blocked-stall negative.
Recovery, as a separate switch with a fixed 2/call and 6/episode budget, is
behaviour-neutral when off (0 row differences vs the untouched baseline) and **does
not improve** the dynamic stage when on (landed_rate 0.50 -> 0.50, +41 % sim steps).
The remaining PiPER failure is joint-space convergence inside the step budget; that
has to be fixed in the control layer, and this verifier only makes it measurable.
