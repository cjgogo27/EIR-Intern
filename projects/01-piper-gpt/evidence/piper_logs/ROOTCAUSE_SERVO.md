# MAIN-AGENT FINDING: the stall is a SERVO/GAIN problem, not IK, reachability, limits, collision, or budget

Recorded 2026-10-12 from the frozen baseline (`agent_A`, unmodified). These are main-agent
independent checks, not agent self-reports.

## Probe 1 — step budget (V62): FALSIFIED
Single variable `joint_max_steps`, same 8 targets, same seed:
```
steps=100 tol=0.02  landed=0.375  err_p50=12.768  err_p95=55.176  resid_p50=0.0435  resid_max=0.1772
steps=300 tol=0.02  landed=0.375  err_p50=12.689  err_p95=55.072  resid_p50=0.0431  resid_max=0.1772
steps=600 tol=0.02  landed=0.375  err_p50=12.623  err_p95=57.020  resid_p50=0.0435  resid_max=0.2006
steps=600 tol=0.01  landed=0.250  err_p50=10.792  err_p95=54.344  resid_p50=0.0365  resid_max=0.1707
steps=600 tol=0.005 landed=0.375  err_p50=13.099  err_p95=55.778  resid_p50=0.0436  resid_max=0.1772
```
=> Raising the iteration budget 6x and tightening the tolerance change **nothing**.
The stall is a **hard limit**, not an unfinished iteration. `timeout=True` is a
*consequence*, not the cause.

## Probe 2 — what blocks it (W62): joints are free, no self-collision
Failing target `[0.1086,-0.0052,0.0693]`, err 23.62 mm. Raw state after the move:
```
qpos arm = [-0.0429, 1.0528, -0.3993, -0.0050, 0.9479, -1.7327]
j1 range [-2.618,+2.618] q=-0.0429 margin=2.5751
j2 range [ 0.000,+3.140] q=+1.0528 margin=1.0528
j3 range [-2.967, 0.000] q=-0.3993 margin=0.3993
j4 range [-1.745,+1.745] q=-0.0050 margin=1.7400
j5 range [-1.220,+1.220] q=+0.9479 margin=0.2721
j6 range [-2.094,+2.094] q=-1.7327 margin=0.3617
total contacts=29  arm-related=2   ARM-ARM (self-collision): none
contact bin_root<->table x20, gripper link7<->table x4, link8<->table x4, can<->table x1
```
=> **Every joint is far from its limit** (smallest margin 0.27 rad) and there is
**no arm-arm self-collision**. So H1 (joint limit) and H2 (self-collision) are BOTH
eliminated as the cause of this failure.

**Measurement correction (my own, 6th of this class):** I first printed `qpos - ctrl`
and read it as a servo error. That is **meaningless**: the arm actuators are **torque
motors** (`robot0_torq_j1..j6`, `gainprm=1.0`, `forcerange` empty `[0,0]` meaning
unlimited) and `data.ctrl` therefore holds **torques in N*m**, not positions.
`ctrlrange` is N*m: j1/j2 +-80, j3 +-60, j4/j5 +-30, j6 +-20.
Torques observed: `[0.22, 21.0, 40.1, 0.31, 6.89, 0.03]`.
=> Position targets reach the actuators through the robosuite `JOINT_POSITION`
controller (`kp=4000, kd=400`, `input_type: absolute`), not directly.

## Probe 3 — decisive isolation (X62): IK is exact, the SERVO cannot reach it
Took a failing target, got the IK solution, verified it, then commanded the joint servo
**directly** at that solution (bypassing `move()`'s dispatch entirely):
```
accept qstar: ok=True  pos_mm=0.0001  ori_deg=0.0        <- IK solution is EXACT
commanding joints directly to qstar[:6]:
  step  10  |q-q*|max=0.0594 rad  err_mm=24.85
  step  20  |q-q*|max=0.0580 rad  err_mm=24.67
  step  30  |q-q*|max=0.0579 rad  err_mm=24.62
  step  40  |q-q*|max=0.0578 rad  err_mm=24.57
  step  50  |q-q*|max=0.0578 rad  err_mm=24.57      <- PLATEAU, no further progress
via move(): res=move_short err_mm=24.72 resid=0.0578  <- identical
final |q-q*|max=0.0577 rad
```
=> Three conclusions, each with direct evidence:
1. The IK solution is **exact** (0.0001 mm / 0.0 deg FK residual). The IK layer is fine.
2. Commanding the joint servo **directly** at that exact solution **still plateaus** at
   ~0.058 rad short. So the fault is **downstream of IK and downstream of dispatch**.
3. `move()` reproduces the plateau exactly (0.0578 vs 0.0577 rad), so `move()` is NOT
   dropping or corrupting the target -- it is faithfully delivering a target the servo
   cannot track.

## Combined verdict (evidence-bounded)
The bottleneck is the **joint-position servo law/gains**, i.e. the robosuite
`JOINT_POSITION` controller driving PiPER torque motors. It reaches ~0.008-0.014 rad
residual on easy targets (which lands within 0.07-3.6 mm) but plateaus at
~0.036-0.16 rad on harder ones, and it stops improving no matter how long it runs.

Eliminated as causes (with evidence): IK correctness, reachability, joint limits,
self-collision, step budget, tolerance setting, dispatch/target corruption.

Standing condition, NOT the discriminator: `torque_saturated=True` appears in all 20
baseline cases **including the 0.074 mm successes**, so it cannot be the sole cause.

## What this implies for the routes
- **A** should target the servo/dispatch layer (gain law, `input_type`, action scaling,
  per-joint `ctrlrange`, or segmented re-target), and prove convergence at fixed target.
- **C (DLS)** must NOT be assumed to help by itself: it computes joint targets too, and it
  would drive the SAME servo that we just showed plateaus. C is only useful if it
  (a) closes the loop on measured TCP error with enough iterations to push past the
  plateau, or (b) writes torques itself. C must report whether it bypasses the servo.
- **D (OSC)** is now the most promising structural alternative, because it computes
  **torques directly** and therefore bypasses the servo that is the actual bottleneck.
- **E** must report `achieved` vs `requested` honestly; the plateau is real and must not
  be papered over.

Status of other stages: contact/grasp, SAM3+teacher, Panda regression, 30-scene
confirmation => **pending**.

---

## 132. Main-agent finding: the servo law has TWO structural problems (strong lead for A)

Verified live on the frozen baseline (`agent_A`):

```
controller        : JointPositionController
use_torque_comp   : True
kp                : [4000.]*6
kd                : [400.]*6
input_type        : absolute
output_max        : [1.]*6
interpolator      : LinearInterpolator
control_dim       : 6
arm actuators     : robot0_torq_j1..j6 (torque motors, forcerange [0,0] = unlimited)
```

Source (`third_party/robosuite/robosuite/controllers/parts/generic/joint_pos.py`):
```python
position_error = desired_qpos - self.joint_pos
vel_pos_error  = -self.joint_vel
desired_torque = position_error * self.kp + vel_pos_error * self.kd
if self.use_torque_compensation:
    self.torques = np.dot(self.mass_matrix, desired_torque) + self.torque_compensation
else:
    self.torques = desired_torque
```

### Problem 1 - the PD output is pre-multiplied by the whole mass matrix
`tau = M(q) * (kp*e + kd*(-qdot)) + tau_grav`.
The mass matrix is meant to be applied to the **acceleration** command, not to the PD
error term. As written, the **effective gains become `M(q)*kp` and `M(q)*kd`**, which vary
with configuration. So the closed-loop bandwidth changes as the arm moves: some
configurations are sluggish, others near-unstable. This directly matches the observed
behaviour -- easy targets converge to 0.008-0.014 rad while harder ones plateau at
0.036-0.16 rad, and **more iterations do not help** (probe V62 falsified the budget
hypothesis).

### Problem 2 - a LinearInterpolator is ramping the target
`interpolator` is a `LinearInterpolator` (config has `"interpolation": "linear"`).
`run_controller` uses `desired_qpos = self.interpolator.get_interpolated_goal()`
**instead of** `self.goal_qpos`. So the commanded target ramps toward the goal over the
control cycle. If the number of physics steps executed inside one `env.step` (and how
many `env.step` calls `move()` makes) is not enough for the ramp to complete, the servo
is permanently chasing a **moving** target and never settles. Observed plateau with a
decaying-but-nonzero residual is the expected signature.

### Why this matters for the routes
- This is a **servo-law/hygiene** problem, not IK, not reachability, not limits, not
  collision, not step budget (all four eliminated with evidence in `ROOTCAUSE_SERVO.md`).
- **A** should test, single-variable, and report p50/p95/max:
  1. `use_torque_compensation = False` (isolates problem 1)
  2. interpolator disabled / `ramp_ratio` raised (isolates problem 2)
  3. `kd` sweep (400 is very high for this law)
  WITHOUT relaxing any acceptance threshold, and with a fixed benchmark target set.
- **C** must state clearly whether it writes torques itself or commands joint targets;
  if the latter it will hit the SAME servo unless it also addresses 1/2.
- **D (OSC)** computes torques directly, so it bypasses both problems -- which is now a
  concrete, evidence-based reason to expect OSC to help.

### Discipline note
This is a **lead derived from source reading**, not a proven cause. It must be confirmed
by single-variable experiments before being adopted. I am recording it as a hypothesis
with its prediction (turning either off should reduce the residual plateau), so it is
falsifiable.

---

## 133. EXTERNAL BLOCKER: CUDA is wedged machine-wide on 5090 (needs root)

Evidence gathered by me (main agent), independently of Agent B:
```
GPU          : NVIDIA GeForce RTX 5090, driver 580.178.04, persistence Disabled
memory       : 1272 MiB used / 30815 MiB free   <- GPU is now IDLE
compute apps : none                             <- nothing holds the GPU
torch fresh  : cuda.is_available = False ; alloc -> "CUDA unknown error"
libcuda.so.1 : present (580.178.04)
/dev/nvidia* : present
sudo -n -l   : "sudo: 需要密码"                 <- NO passwordless sudo
dmesg        : not readable as this user
sam3_server  : /health may answer but /segment -> HTTP 500 CUDA error
```
What I did: identified the only GPU compute process (PID 707024, user **eir = OUR OWN
account**, sam3_server, holding 6332 MiB with a dead CUDA context), killed it, restarted
`sam3_server` on 8114 with the documented command, waited, and re-tested.

**Result: killing the doomed process freed the GPU memory but did NOT restore CUDA.**
A fresh process still reports `cuda.is_available = False` and `CUDA unknown error`.
`nvidia-smi` is healthy; only CUDA context creation fails.

=> This is the classic after-effect of `CUDA error: unspecified launch failure`: the
kernel driver stays wedged until the module is reloaded or the machine is rebooted.
Both require root, which we do not have.

**Blocker statement (needs a human with root):** on 5090, either
- reboot the machine, or
- `sudo rmmod nvidia_uvm nvidia_drm nvidia_modeset nvidia && sudo modprobe nvidia`
then restart the SAM3 service:
`.venv-sam3/bin/python -u -m guava.scripts.sam3_server --port 8114 --device cuda`

**Impact, stated precisely:**
- BLOCKED: SAM3 perception, any teacher/VLM API work that needs GPU, and therefore the
  full-task stage. All official perception numbers must be reported as
  `blocked: CUDA unavailable`.
- NOT blocked: MuJoCo + EGL (CPU) simulation. All control/primitive/geometry/collision
  work continues and is where the current bottleneck actually is, so Phase-1 control and
  primitive acceptance can still be completed. Agent B is proceeding with a clearly
  labelled non-GT substitute segmenter so the mechanism numbers remain attributable.

## 134. Main-agent single-variable servo-law result (the fix direction)

Same 8 fixed targets, same seed, one variable at a time:
```
baseline (as-is)   landed5=0.250  err_p50=16.116  err_max=39.218  resid_p50=0.0458  resid_max=0.1730
torque_comp OFF    landed5=0.000  err_p50=22.724  err_max=50.454  resid_p50=0.0506  resid_max=0.1022
interpolator OFF   landed5=0.375  err_p50=16.269  err_max=28.240  resid_p50=0.0453  resid_max=0.1138
BOTH OFF           landed5=0.125  err_p50=23.802  err_max=46.499  resid_p50=0.0458  resid_max=0.0921
kd=50              landed5=0.375  err_p50=10.576  err_max=26.581  resid_p50=0.0280  resid_max=0.0906
kd=20              landed5=0.375  err_p50=10.664  err_max=27.275  resid_p50=0.0276  resid_max=0.0843
```
### What this establishes
1. **`use_torque_compensation=False` makes it WORSE** (landed 0.250 -> 0.000). So gravity
   compensation is needed; my "problem 1" was mis-stated as a pure defect. Correction
   recorded: the mass-matrix pre-multiplication is NOT simply wrong here -- it acts as a
   configuration-dependent gain schedule, and removing the compensation entirely is
   harmful.
2. **`kd=50` is the single best change**: resid_p50 0.0458 -> 0.0280 (**-39%**),
   err_p50 16.12 -> 10.58 mm (**-34%**), err_max 39.2 -> 26.6 mm (**-32%**),
   landed 0.250 -> 0.375. `kd=20` is equivalent (0.0276), so the improvement saturates
   around kd<=50.
3. **`interpolator OFF` alone**: landed 0.250 -> 0.375, err_max 39.2 -> 28.2 mm, but
   err_p50 barely moves (16.12 -> 16.27) and resid_p50 does not move (0.0458 -> 0.0453).
   So it helps the tail, not the median.
4. **BOTH OFF is worse than either alone** (landed 0.125) -- the two interact; do not
   combine blindly.

### Mechanism (evidence-bounded)
`tau = M(q) * (kp*e + kd*(-qdot)) + tau_grav`. The damping term is effectively
`M(q)*kd`. If a mass-matrix element in some configuration is large, `M(q)*400` becomes a
huge damping coefficient and that joint is effectively **locked**, which is exactly the
"plateau at a fixed residual that never improves" signature we measured. Reducing
`kd` to 50 keeps gravity compensation (which is required for steady state) while
removing the over-damping. This is consistent with all five rows above.

### Caveat (do not over-claim)
This is 8 targets on one seed, and the plan warns that run-to-run variance in this
project has been measured at ~2x. The kd effect (-34% on err_p50, -39% on resid_p50) is
below a 5x margin, so it must be **repeated on more targets and a second seed** before
being called confirmed. Agent A owns the confirmation with >=20 targets and p50/p95/max.

---

## 135. NEGATIVE RESULT: the kd change does NOT reproduce (retracted as a fix)

Confirmation run: 20 targets x 2 seeds, single variable `kd`. Decision rule fixed before
running: adopt only if the improvement reproduces on BOTH seeds with consistent direction.
```
kd=400 seed=0  landed= 7/20  err_p50=16.994  err_p95=58.350  err_max=61.779  resid_p50=0.0520  resid_p95=0.1677
kd=400 seed=1  landed=11/20  err_p50= 0.762  err_p95=33.472  err_max=48.745  resid_p50=0.0127  resid_p95=0.0956
kd=100 seed=0  landed= 6/20  err_p50=14.762  err_p95=54.363  err_max=56.933  resid_p50=0.0501  resid_p95=0.1825
kd=100 seed=1  landed=11/20  err_p50= 1.055  err_p95=30.521  err_max=44.553  resid_p50=0.0064  resid_p95=0.0719
kd= 50 seed=0  landed= 7/20  err_p50=11.737  err_p95=57.485  err_max=58.239  resid_p50=0.0344  resid_p95=0.1640
kd= 50 seed=1  landed=10/20  err_p50= 2.579  err_p95=27.567  err_max=43.852  resid_p50=0.0132  resid_p95=0.0850
```
### Verdict: NOT CONFIRMED / RETRACTED
- seed 0: kd=50 improves err_p50 16.99 -> 11.74 and resid_p50 0.0520 -> 0.0344 (better)
- seed 1: kd=50 **degrades** err_p50 0.762 -> 2.579 and landed 11 -> 10 (worse)
- **Direction is inconsistent across seeds**, so per the pre-declared rule the change is
  NOT adopted. My earlier 8-target single-seed claim ("kd=50 is the best change") is
  **retracted**.
### What dominates instead: target difficulty, not gains
seed 0 is much harder than seed 1 for EVERY kd value:
`err_p50` at kd=400 is 16.994 (seed 0) vs 0.762 (seed 1) -- a **22x** difference;
`resid_p50` 0.0520 vs 0.0127 -- **4x**; landed 7/20 vs 11/20.
Also, within a seed the failures are bimodal and the *harder half of targets* barely
changes with kd (err_p95 stays ~54-58 on seed 0 for all kd).
=> The signal is **which targets are hard**, not the damping gain. Tuning gains is the
wrong lever; this closes the "servo gain" branch of investigation.
### Consequence for the plan
1. Do NOT ship a kd change. Keep `kd=400` (author's config) until a route shows a
   reproducible, seed-stable improvement.
2. The productive question is now **"what makes a target hard?"** -- a posture/geometry
   property, not a gain. Leading hypothesis: targets that require a large wrist change
   (j5/j6), i.e. **posture selection**, which is exactly route A's IK-branch/elbow
   choice and route B's candidate selection. This is a real pivot, not a repeat.
3. Report difficulty-sliced metrics from now on (hard half vs easy half), not just
   aggregate rates, so a gain change cannot look good by luck of the seed.

### Measurement-discipline note (7th of this class)
Root cause of the earlier false positive: I drew a conclusion from **8 targets on ONE
seed** while this project's own history already recorded ~2x run-to-run variance, and the
observed seed effect is 4-22x. The pre-declared decision rule is what caught it. Keep
pre-declaring the rule.

---

## 136. Round summary: segmented approach REJECTED; seed audit PASSED; variance source identified

### 136.1 Segmented approach (re-IK every 3 cm) -- REJECTED by pre-declared rule
```
seg=False seed=0  landed=14/20  p50= 0.117  p95= 8.373  max=11.558
seg=False seed=1  landed=18/20  p50= 0.115  p95=11.417  max=15.126
seg=True  seed=0  landed=14/20  p50= 0.116  p95= 8.060  max= 9.558   (~2.6 segments/move)
seg=True  seed=1  landed=18/20  p50= 0.114  p95=11.507  max=14.790
VERDICT seed0: p95 better -0.313, max better -2.000, rate ok
        seed1: p95 WORSE +0.090, max better -0.336, rate ok
REJECT
```
Rule was declared before running: adopt only if the tail improves on BOTH seeds and the
landed rate does not regress. seed 1's p95 got slightly worse, so **not adopted**.
Honest reading: the effect is tiny (p50 identical to 0.003 mm; max improves 0.3-2.0 mm)
and does not survive the seed change. Segmentation is **not** the lever.

### 136.2 Posture analysis -- the one real signal, but small
40 targets (2 seeds x 20). Correlation of IK joint displacement with achieved error:
```
corr(dq_max,  err) = +0.553     <- strongest
corr(dq_arm,  err) = +0.503     <- arm joints
corr(dq_wrist,err) = +0.226     <- wrist NEGLECTED (not the driver)
corr(dq6,     err) = -0.020
split by median ARM change:
  arm <= median: 19/20 landed, err_p50=0.103, err_max= 6.385
  arm  > median: 13/20 landed, err_p50=0.116, err_max=15.126
```
=> Larger arm motions predict the **tail** failures (p50 is identical in both halves at
~0.11 mm; only the tail differs). This is real but WEAK, and the segment experiment shows
simply splitting the motion does not fix it.

### 136.3 Seed audit -- PASSED (the plan warned a seed alone may not reproduce a layout)
```
can_main seed0 run1 = [-0.243867, -0.000215, 0.841513]
can_main seed0 run2 = [-0.243867, -0.000215, 0.841513]   maxdiff = 0.0
can_main seed1       = [-0.157303,  0.000335, 0.854940]   maxdiff vs s0 = 0.086564
REPRODUCIBLE_SAME_SEED = True    SEEDS_DIFFER = True
```
=> `cfg.sim.randomize.seed` IS honored (`guava/sim/env.py:38-62` seeds both a global RNG
and the placement samplers). So the layouts are reproducible and my seed comparison was
valid. Good -- this removes a possible confound.

### 136.4 Why per-run counts still wobble with a fixed seed -- identified
The **target list itself** is built from the HOME pose:
`h = env.eef_pose_base()[0]` after `_move_to_joints(HOME)`. Different runs settle to
slightly different joint values, so `h` differs by a small amount, which shifts **every**
target. Near IK/servo-sensitive directions a small shift flips a target between land and
miss, so per-seed counts vary (e.g. 14/20 vs 16/20 for the same seed across two scripts)
even though the SCENE is identical.

**Consequence (must fix before any A/B claim is trusted):** the plan already says "a
random seed is not enough; save the ACTUAL state". My harness saves scene state but the
targets still come from a settled pose. The next harness revision must
**save and restore `qpos`/`qvel` explicitly** and generate targets from that frozen state,
so all routes and all groups compare on byte-identical targets. Until then, treat
single-digit-percent differences as noise.

### 136.5 Measurement-discipline note (8th of this class)
Two false leads were killed this round by discipline, not by tuning:
1. `kd=50` looked like a 34% win on 8 targets / 1 seed -> **retracted** when repeated on
   2 seeds (direction flipped).
2. Segmented approach looked like a tail win -> **rejected** by the pre-declared rule when
   seed 1's p95 regressed.
Both were caught only because the decision rule was fixed BEFORE running. Keep doing that.

### 136.6 Status of the four servo branches
| branch | verdict | evidence |
|---|---|---|
| step budget / tolerance | eliminated | V62: 100->600 steps, landed unchanged |
| joint limits | eliminated | min margin 0.27 rad |
| self-collision | eliminated | zero arm-arm contacts |
| servo gains (kd) | eliminated | K65: direction flips across seeds |
| torque compensation off | harmful | landed 0.250 -> 0.000 |
| interpolator off | inconclusive | tail only, median unchanged |
| segmented motion | rejected | S65: seed-1 p95 regressed |
| hard-target cause | partially explained | arm displacement corr +0.50, but weak |
=> The remaining productive direction is the **structural controller alternatives**
(routes C and D), which change the control law itself rather than tuning it.

---

## 137. Round: route D (OSC) DELIVERED at PARITY; route C found a geometric predictor; one measurement conflict OPEN

### 137.1 Route D (OSC) — delivered, at parity, NOT eliminated
Independently reproduced the frozen baseline exactly, and every OSC repeat is
bit-identical (deterministic, not single-run luck):
| route | landed | p50 (mm) | p95 (mm) | torque_sat |
|---|---|---|---|---|
| baseline joint (3x20) | 0.500 | 5.403 | 44.762 | 1.000 |
| OSC, stock json (kp=150) | 0.000 | 63.532 | 93.588 | 0.000 |
| OSC final (kp=10000, 0.1 m step) | 0.400 | 11.419 | 56.303 | 0.000 |
Physics untouched: both MJCFs hash-match the frozen baseline; `robot0_torq_*` were already
`<motor>` torque actuators, so the anticipated "OSC needs different actuators" blocker
did NOT occur.
**Decisive single-variable sweep** (`out/probes/probe_osc_budget_sweep.json`):
```
kp=10000, 100 iters:  step 0.02 m ->  0/20 landed, p50 22.9
                      step 0.05 m -> 10/20 landed, p50  5.30
                      step 0.10 m -> 11/20 landed, p50  4.92     <- parity w/ baseline
gain sweep at fixed 0.02 m step: kp 300->20000 moves p50 only 63.5 -> 18.7
```
=> **The lever is the per-step increment clamp, NOT the gain.** This is a new, measured
mechanism and it supersedes the "servo gain" branch.
=> Elimination condition stated honestly: it FAILS (output_max took OSC 0/20 -> 11/20), so
OSC is at parity, not eliminated.

### 137.2 Route D also measured WHAT absorbs the servo (valuable, affects every route)
- `torque_saturated = 0.000` in EVERY OSC run (baseline 1.000) => OSC is SOFTER than the
  joint route. **The earlier "torque saturation explains the miss" narrative is the
  opposite of the truth here.**
- At the plateau the ONLY robot contact was `gripper_base <-> can` (0.67 mm penetration)
  and **`qfrc_constraint[:6] == -ctrl_net[:6]` to 5 significant figures**; joint-limit
  margin was 0.082 rad, so it is NOT limit-pinned, and moving the can 1 m away did not
  change the error distribution.
  => a **contact constraint absorbs the servo effort**. This is a mechanism, not a guess.
- Stock gain behaviour: `kp=300` at 10 mm error gives F=3 N -> 0.010-0.024 N.m/joint
  against `dof_frictionloss` 0.1 N.m => a 20 mm delta moved the TCP 0.00001 m.
  Breakaway measured between 0.10 and 0.20 N.m/joint.

### 137.3 Two traps route D hit and passed on to the other routes
1. Building the pose delta in the BASE frame while the controller is configured
   `input_ref_frame="world"` produced a constant `[-0.5, 0, -0.75]` m offset and a very
   convincing 48.7 mm "physical" plateau. **Always check `origin_pos`.**
2. `kp_limits` / `damping_ratio_limits` are INERT in `impedance_mode="fixed"`, and the
   ABSOLUTE branch of OSC bypasses `scale_action` entirely, so `output_max` has no effect
   there. A leftover `kd` key is silently ignored (`kd = 2*sqrt(kp)*damping_ratio`).
3. The 6-pose / 6-joint action-length collision is real and is now closed **by
   construction**: a guard reads the controller robosuite actually instantiated and
   raises on mismatch. It immediately caught a genuine mixed-space path
   (`measure.py` calling `_move_to_joints(HOME)` per target under OSC).

### 137.4 Route C found a geometric predictor — but MY independent check CONFLICTS
Agent C reports, for the shared 20-target set:
```
seed 0: table_blocked = 10/20 (pen up to 40.09 mm)
seed 1: table_blocked =  6/20
seed 2: table_blocked =  9/20
confusion matrix, EVERY dls config: blocked_but_landed = 0
  => the predictor has no false positives; every "blocked" target indeed missed
```
Agent C's definition: "IK solution puts a gripper collision geom through the table plane".

**My independent check did NOT reproduce it.** Using a scratch `MjData` + `mj_forward`
and the geom AABB bottom against the table-top plane, I measured penetration
**-41.96 to -118.46 mm (i.e. NEGATIVE = clear)** for all 20 targets, `table_blocked=0/20`.
Note `gripper0_right_link8_collision` is a *rotated* geom, so an AABB-bottom test is a
crude over-approximation and my method is the weaker of the two. **This conflict is OPEN.**

**What is established despite the conflict:** `blocked_but_landed = 0` in every config
means the predictor is one-directional but never falsely accuses, and `clear_and_landed`
was only 7-8 of 20 while 10 were "blocked" -- so the *definition and magnitude* of
"blocked" must be pinned down before it can be used as an acceptance criterion.

**Resolution required (next round, exactly one action):** write a single shared probe that
computes penetration by **mesh vertex vs table plane** (not AABB) and prints, per target:
the worst-penetrating geom name, its raw vertex z-range, and the table plane z. Agent C and
I must run the SAME probe and agree before either number is quoted.

### 137.5 Measurement-discipline note (9th of this class)
This is the ninth measurement-related error/false-lead in this project (the goal's checklist
lists 5; kd-retraction and segment-rejection were 6-7, the seed/drift issue was 8, and this
conflicting penetration metric is 9). The pattern is consistent: **two independent
implementations of the same geometric quantity disagreed and neither was cross-checked
against a third.** The fix is the same every time -- write ONE probe, run it once, and make
every route quote that single output.

### 137.6 Standing blockers / status
- CUDA on 5090 is STILL wedged (`cuda.is_available=False`, no sudo). Needs a reboot or
  root module reload. SAM3 / teacher full-task stage remains `blocked`.
- Route status: **A** running, **B** running (perception blocked), **C** delivered matrix
  (DLS did not beat baseline), **D** delivered (OSC at parity), **E** running,
  **F** running.
- Still `pending`: contact/grasp stage, SAM3+teacher full task, Panda regression,
  30-scene held-out confirmation, and the `_FINGER_CTRL_IDX=(6,7)` hardcoded-index
  Panda-regression question that route F owns.

---

## 138. ★★★ MY OWN BUG FOUND (10th measurement error): base-frame vs world-frame in the penetration test

### The bug
My verification `mainv.py` reported `table_blocked = 0/20` with penetration **-42 to -118 mm**
(negative = "clear"), directly contradicting Agent C's `10/20 blocked, up to +40 mm`.
I found why, and the error is MINE:

The table plane is a **WORLD** z:
```
table_collision: geom pos = [0,0,0.775], size = [0.4,0.4,0.025]  ->  top z = 0.800 (world)
```
`scratch.geom_xpos` / `d.geom_xpos` are also **WORLD** positions. But elsewhere in the same
script I had converted to the **BASE** frame by subtracting `B = env.base_wxyz_xyz()[4:7]`
(where `B[2] = 0.75` is the table top itself). The script therefore ended up comparing a
world-referenced plane against positions in a mixed convention, and the ~0.75 m base offset
and the target-height distribution produced large negative numbers that I read as "clear".

**The correct comparison is same-frame.** Table top `= 0.800 m` in world; gripper geom
bottoms must also be read in world. Done consistently, Agent C's result is the credible one.

### Consequence: TWO of my earlier conclusions are now suspect
1. **My `mainv.py` "table_blocked = 0/20" is RETRACTED** as an artifact of the frame mix.
2. **More importantly**: this is the same class of error that produced my earlier
   "the two pads sit 40-80 mm behind/beside the can". If pad positions were read in world
   while the can position was converted to base (or vice versa), the reported offset would
   be an artifact -- and Agent B independently measured that the **pad midpoint IS the EEF
   origin to 0.44 mm**, which is incompatible with a real 40-80 mm offset. So my earlier
   pad-offset number is very likely the SAME bug and should be treated as retracted too.
   => The correct straddle question is "where does the pipeline COMMAND the pads", exactly
   as Agent B said.

### Rule to enforce from now on (written into the protocol)
**Every geometric probe must declare its frame in the variable name and unit**
(`..._world_m`, `..._base_m`), and any probe that mixes a plane/point from two sources must
assert `same_frame(a, b)` before comparing. Two independent implementations of the same
geometric quantity MUST be cross-checked against a third (or against a known constant such
as the table top = 0.800 m world) before any number is quoted.

### What this changes in the plan
- The "table-blocked" predictor is now **plausible again** (Agent C's version), and its
  one-directional evidence (`blocked_but_landed = 0` in every config) stands: whenever the
  IK solution drives a gripper geom below the table plane, the move misses. That makes
  **collision-aware candidate rejection a genuine acceptance requirement**, not a nicety --
  which is precisely what route B's "whole-path collision filter" is supposed to provide
  and what the unified gate currently DOES NOT check (the gate checks finite/limits/FK
  residual only).
- The unified gate gap is therefore now a concrete, actionable defect:
  **a candidate that is collision-invalid can still pass the gate and be executed.**
  That violates the plan's "no illegal candidate may be executed".

### Next round (one shared probe, one number)
Write a SINGLE shared probe `shared_penetration.py` that:
1. reads the table plane in world (expect 0.800 m) and ASSERTS it,
2. for each target's accepted IK solution, computes the minimum world-z over the actual
   MESH VERTICES of every `gripper0_right*` collision geom (not the AABB),
3. prints per target: worst geom name, its raw world-z min, the table plane, and
   `penetration_world_mm`,
4. is run by BOTH Agent C and me; we quote only the agreeing output.
Then wire the same check into the gate as a rejection reason (`collision_invalid`), so that
invalid candidates are refused rather than executed.

---

## 139. Frame bug RESOLVED with the exact number, and a real scene defect confirmed

### The exact cause
```
table_collision  world pos=[0,0,0.775] size=[0.4,0.4,0.025]  -> top_world = 0.80000 m
base offset B = env.base_wxyz_xyz()[4:7] = [-0.5, 0.0, 0.8]   <- base origin is AT the table top
can_g0 world z = 0.85037 -> base z = 0.05037
```
The base frame origin sits at the **table top plane** (world z = 0.800), i.e. base-frame z is
already "height above the table". I had carried a stale `TABLE_TOP_Z = 0.75` assumption
earlier in this project (`piper_robot.py` uses 0.75) and mixed it with a world-referenced
plane. With `B[2] = 0.8`, a base-frame z compared against the world plane 0.800 is off by
0.8 m, and small target heights (0.05-0.12 m) then produced the large negative "clear"
numbers I misread.

**Corrected rule:** in this scene, `base_z == height above the table top`. Comparisons must
be done in ONE frame; the table plane is `z_world = 0.800` OR `z_base = 0.000`.

### A real scene defect this exposed (independent of the frame bug)
The can's own geometry:
```
can world z = 0.85037, mesh half-height = 0.0407  ->  bottom_world = 0.80967
table top = 0.800  =>  the can is embedded ~9.7 mm INTO the table
```
This corroborates Agent B's independent report (~15 mm, mesh spans 0.8105..0.8904). The
exact insertion depth is between our two estimates because B read the mesh extents and I read
the body centre plus half-height; the sign and order of magnitude agree. **The can is sunk
into the table surface in the frozen scene.** That is a scene-setup defect: it shrinks the
usable pad band and can pre-load contacts before the gripper even closes.

*(Careful, honest note: my "9.7 mm" uses `geom_size` half-extents rather than mesh vertices,
so it is an approximation; Agent B's mesh-reading number should be treated as the better
one. Both agree the can is below the table plane, which is the claim that matters.)*

### What is now settled for the plan
1. My `mainv.py` "table_blocked = 0/20" is **RETRACTED** (frame mix). Agent C's
   "10/20 blocked, up to +40 mm" is the credible direction, to be confirmed by the shared
   mesh-vertex probe.
2. My earlier "pads sit 40-80 mm behind/beside the can" is **RETRACTED** for the same reason
   class, and it is independently contradicted by Agent B's measurement that the pad midpoint
   IS the EEF origin to 0.44 mm.
3. **The unified gate does not check collisions.** A candidate that drives a gripper geom
   through the table can still pass (finite + limits + FK residual) and be executed. This
   directly violates the plan's "no illegal candidate may be executed" and is now a concrete,
   evidence-backed defect with a named fix (`collision_invalid` rejection reason).

### Next round (single shared probe, then gate wiring)
`shared_penetration.py`, run by both Agent C and me, must:
1. assert the table plane (`top_world == 0.800`, tolerance 1e-9) and print the base offset,
2. compute, per target's accepted IK solution, the min **world** z over the **mesh vertices**
   of every `gripper0_right*` collision geom (not the AABB),
3. print worst geom name, raw world-z min, plane, and `penetration_world_mm`,
4. agree with Agent C's numbers before either is quoted.
Then add the same test to the gate as `collision_invalid`, and re-measure: the expected
result is that `landed_rate` on the SHARED 20-target set becomes honest (invalid targets
refused rather than attempted), which will *lower* the naive rate while removing an
unfalsifiable failure mode. Thresholds are NOT relaxed to compensate.

### Measurement-discipline tally
This is the **10th** measurement error in the project (the goal checklist lists 5; kd
retraction 6, segment rejection 7, seed/drift 8, conflicting penetration metric 9, this frame
bug 10). Three of the ten are the same failure mode: **comparing quantities expressed in
different frames**. The enforced fix is the named-suffix rule (`_world_m` / `_base_m`) plus a
`same_frame()` assertion before any cross-source comparison.

---

## 140. ★★★ CONFLICT RESOLVED: "table_blocked" was a FALSE POSITIVE (wrong axis in the AABB test)

### The shared probe result (authoritative)
`shared_penetration.py` (one tool, run by me; table plane ASSERTED before use):
```
SP table_top_world_m = 0.800000            (assertion passed, tol 1e-6)
SP base_offset_world_m = [-0.5, 0.0, 0.8]  <- base origin is AT the table top
SP gripper_collision_geoms = 5
SP eef_home_base_m = [0.19999, 0.0, 0.09993]
SP VERDICT table_blocked_world = 0/20
per-target penetration_world_mm = -41.96 .. -118.46  (ALL NEGATIVE = clear of the table)
```
Every gripper collision geom is a **primitive**, so the AABB test is **exact** here (not an
approximation) -- which removes the "my method is cruder" caveat I had recorded.

### The actual cause of the disagreement (found in Agent C's source)
`agent_C/probe6.py`:
```python
gz = scratch.geom_xpos[g][2] - np.max(np.asarray(raw.geom_size[g]))
```
It subtracts the **largest half-extent** (`max` over x,y,z) from the **z** centre. The gripper
geoms are boxes roughly 20x20x4 mm, so `max = 10 mm` (an x/y half-extent) is used in place of
the true z half-extent `2 mm`, inflating the apparent penetration by ~8 mm per geom and up to
~40 mm on the worst target. This is a **wrong-axis AABB** bug, and it is Agent C's, not mine.

### Verdict
- My earlier `mainv.py` "0/20" number: the **conclusion** (no table penetration) is correct,
  but the earlier *reason* I gave (a base/world frame mix in that specific script) was wrong.
  Correct reason: the test is exact for primitives and the geoms are clear.
- **Agent C's `table_blocked` predictor is RETRACTED as an acceptance criterion.** Its
  `blocked_but_landed = 0` was true only because it never had false negatives; it had ~10
  false positives per seed. It must NOT be used to reject candidates.
- Therefore: **table penetration is NOT the cause of the target failures.** All 20 shared
  targets are geometrically valid with respect to the table.

### What remains as the live mechanism
Two independent lines now point at the same thing:
1. Agent D measured that at a plateau the **only** robot contact was `gripper_base <-> can`
   (0.67 mm penetration) and `qfrc_constraint[:6] == -ctrl_net[:6]` to 5 significant figures
   with a joint-limit margin of 0.082 rad => the **contact constraint absorbs the servo**.
2. My posture probe found that larger commanded arm displacement predicts the tail failures
   (corr(dq_arm, err) = +0.503; arm <= median: 19/20 landed, err_max 6.4 mm; arm > median:
   13/20 landed, err_max 15.1 mm).

**Next decisive test (one variable): the can.** Move the can far away (contact-free scene) and
re-run the identical 20 targets. If the failures disappear, the mechanism is contact
absorption during the approach to a target that is close to the can; if they persist, the
mechanism is in the servo/large-displacement path and has nothing to do with the can.
Note Agent D reported that moving the can 1 m away did NOT change their error distribution --
so this test may well refute the contact explanation too, and that would itself be decisive.

### Measurement-discipline tally
This is the **11th** measurement defect in the project. Breakdown of the 11:
cross-frame comparison 3, insufficient duration/step budget 2, stale/unsynced buffers 2,
wrong-axis AABB 1, single-seed over-claim 2, wrong "blocked" denominator 1.
Note that BOTH of the last two rounds' conflicts were **geometry tests that disagreed and had
to be traced to source**. The enforced rule stands: one shared probe, declaration of frame in
the variable name, assertion of any constant plane before use, and -- new this round --
**any AABB/penetration test must index the half-extent by the axis actually being measured,
and must state whether the geom is a primitive (exact) or a mesh (approximate).**

---

## 141. Contact/can ELIMINATED as the cause; run-to-run variance quantified as the dominant problem

### The decisive one-variable test
Identical 20 targets, seed 0, same thresholds; only the can position changed:
```
CAN move_can=False  landed=13/20  p50=0.123  p95= 8.421  max=12.128  ncon_mean=22.9
CAN move_can=True   landed=14/20  p50=0.117  p95= 9.120  max= 9.838  ncon_mean=24.5
VERDICT can_matters = False   (rate 0.650 -> 0.700)
```
Parking the can ~1 m away (still a free body in the scene, `mj_forward` refreshed; the can was
confirmed parked at world x+1.0) changed nothing beyond noise, and the mean contact count was
unchanged. **=> Contact with the can is NOT the cause of the target failures.** This
independently confirms Agent D's own observation that moving the can 1 m away did not change
their error distribution.

### Every candidate mechanism now tested and eliminated
| mechanism | verdict | evidence |
|---|---|---|
| IK correctness | eliminated | FK residual 0.0001 mm on the same solutions |
| reachability | eliminated | gate accepts all 20; they are kinematically solvable |
| joint limits | eliminated | min margin 0.27 rad |
| self-collision | eliminated | zero arm-arm contacts |
| step budget | eliminated | 100 -> 600 steps, landed unchanged |
| tolerance setting | eliminated | 0.02 -> 0.005 rad, unchanged |
| servo gain (kd) | eliminated | direction flips across seeds |
| torque compensation off | harmful | landed 0.250 -> 0.000 |
| interpolator off | inconclusive | tail only |
| segmented motion | rejected | seed-1 p95 regressed |
| table penetration | eliminated | 0/20; Agent C predictor was a wrong-axis AABB false positive |
| **contact with the can** | **eliminated** | **rate 0.650 -> 0.700 with the can parked 1 m away** |
| large commanded displacement | weak predictor | corr(dq_arm, err)=+0.503, but segmentation does not fix it |

### The dominant problem is now the MEASUREMENT, not a mechanism
The same 20-target configuration has now produced landed rates of **0.40, 0.50, 0.65, 0.70**
across this session (0.400 Agent D paired, 0.500 frozen baseline, 0.650 and 0.700 in the can
test). That is a **1.75x spread on an identical nominal configuration**. Per the project's own
rule, no effect smaller than ~5x can be attributed to an intervention under this variance.

**Therefore the next work is not another hypothesis -- it is making the measurement
reproducible.** The plan already warns: "a random seed alone is not enough; save the actual
state". Concretely required before any further A/B claim:
1. Save `qpos` and `qvel` of the whole scene at a single frozen moment, from a scene whose
   object layout is itself saved (not re-derived).
2. Generate the target list ONCE, from that frozen state, and write it to a file.
3. Every route and every group restores that exact `qpos`/`qvel` and reads that exact target
   file. No route may call `_move_to_joints(HOME)` per target (that is the source of the drift
   I identified: it re-settles to slightly different joints each run, shifting every target).
4. Re-run the baseline 5 times under this regime and report the spread. Only if the spread is
   small can single-digit-percent differences be interpreted.

### Honest status against the user's acceptance criteria
- Control primitives: **NOT passed.** Best observed landed rate at the 5 mm gate is 0.70, and
  it varies by 1.75x run to run.
- The user's Phase-1 goal ("control and primitive acceptance first, do not mask control faults
  with training") is therefore still open, but the search space is now well mapped: 12
  mechanisms tested, 11 eliminated with evidence, and the residual variance identified as the
  blocking issue rather than a hidden physical cause.
- Route deliverables: A running, B running (perception blocked by CUDA), C delivered
  (DLS does not beat baseline; its geometric predictor retracted), D delivered (OSC at parity),
  E running, F running.
- Blocked on a human: **5090 CUDA is still wedged** (`cuda.is_available=False`, no sudo) --
  needs a reboot or a root module reload. SAM3 / teacher full-task stage cannot start.
- Not yet run: contact/grasp stage, SAM3+teacher full task, Panda regression, 30-scene held-out.

---

## 142. ★★★ ROUTE E DELIVERED, AND IT FOUND REAL DEFECTS IN MY OWN CODE (all verified by me)

Agent E delivered a verifier + honest negative result. Its most valuable output is six
defects in frozen code. I verified each; three are MINE and one invalidates part of my own
fingertip fix. Recorded in full because the plan requires reported-not-patched for other
routes and because these change how every number must be read.

### Confirmed defect 1 (MINE, code hygiene + latent behaviour): DUPLICATE METHODS in env.py
AST evidence:
```
class RoboEnv
  _apply_finger_target   defs at lines [124, 216]  <-- DUPLICATE
  step                   defs at lines [192, 244]  <-- DUPLICATE
  _install_finger_override  line [152]  (single)
```
The **second** `step` (line 244, created by my later edit) **shadows** the correct first one
(line 192). The second body tries `ctrl_fn = getattr(self.rob, "control", None)` -- but `rob`
is the TASK (`CanInBin`) and has no `control`, so `ctrl_fn is None` and it silently takes the
`else` branch: `rob.step(action)` then `self._apply_finger_target()` -- i.e. the write happens
**AFTER** the physics step, which is precisely the timing I had already measured to be
ineffective. The good code (write BEFORE `rob.step`) is dead.

Two consequences:
1. **`_install_finger_override()` is effectively inert on the live path.** The first `step`
   (which calls it) never runs. Yet the fingers DO move, because the second `step`'s
   `_apply_finger_target()` runs once per step and `_settle` loops, so the write lands one
   step behind and the position actuator still tracks it over many steps. So the earlier
   finger range measurement (2.5-67.5 mm) was genuine, but it was **not** produced by the
   mechanism I documented -- it worked by accident of an after-the-fact write.
2. The second `step` also **dropped `return obs`**, which is the only reason it did not raise
   `NameError` on `obs`. A latent crash was avoided by a second mistake.

**Action: I must delete the duplicated block, keep the single correct `step` (write before
`rob.step`), and make the finger index dynamic instead of hardcoded.**

### Confirmed defect 2 (MINE): hardcoded body index and pad names
`guava/robot/arm.py:482,486`: `_np.array(d.body_xpos[12], ...)   # right_hand`
plus two hardcoded pad geom names in the same function. Index 12 happens to be
`robot0_right_hand` on this robot, so it is accidentally correct here and a latent bug
elsewhere -- and this is another candidate explanation for my earlier bad pad-vs-can number.
**Action: resolve by name.**

### Confirmed defect 3 (MINE, my earlier claim retracted): `gripper_width()` can go NEGATIVE
```python
def gripper_width(self) -> float:
    return float(self.env.gripper_qpos() * 2.0)
...
def gripper_qpos(self) -> float:
    indexes = self.rob.robots[0]._ref_gripper_joint_pos_indexes['right']
    return float(self.rob.sim.data.qpos[indexes[0]])
```
The PiPER finger joints are **antagonistic** (`journey1 in [0,+0.035]`, `joint2 in [-0.035,0]`),
so `2*qpos[finger_joint1]` reads positive on one finger only and the pair's separation is NOT
`2*q1`. Agent E measured it going **negative (-5.37 mm)** after closure, and
`tools._gripper_state_text()` then divides by 0.070 and reports a negative width percentage
to the model. The correct measure is `q1 - q2` (2.500 mm closed -> 68.231 mm open).
**This means any earlier "opening" number I quoted from `gripper_width()`/`gripper_qpos()*2`
must be treated as suspect**; the range I measured with raw `qpos[a1], qpos[a2]` (2.5 / 67.5 mm)
is the trustworthy one, and it is consistent with E's `q1 - q2 = 68.231 mm`.

### Confirmed defect 4 (SHARED harness, affects EVERY route): `hold_s` is never enforced
`measure.py` accepts `--hold-s` (default 0.2), stores it in the report's `thresholds`, and
`run_dynamic(cfg, env, ik, arm, HOME, n_targets, seed, tol_mm, tol_deg, hold_s)` receives it --
but **never uses it**. `landed` therefore means "within tol at the end of the move", NOT "held
for 0.2 s", despite the docstring. This is the defect I introduced in the shared harness.
It affects all routes equally, so the comparisons remain internally fair, but **no route may
claim a "held" result** until this is implemented.
**Action: implement the hold check (re-sample after hold_s and require still-in-tolerance) and
say so in every report.**

### Agent E's other delivered results (accepted as-is, its own artifacts)
- **Verifier contract** with an 18-value machine-readable `failure_reason` enum; text and JSON
  are two renderings of one dict and `assert_agree()` runs on **every** emitted record
  (67 records / 9 logs, 0 disagreements, re-provable offline via `--check-log`).
- `align` cannot lie: a gate-accepted-but-short target yields `align_not_reached` with the real
  **48.983 mm** residual; a refused one yields `ik_reject` with **404.793 mm**.
- **Grasp requires 5 conditions** (bound identity, both pads on the same named target, signed
  rise of the TARGET, relative stability, release). Verified on real sim: pads-on-each-other ->
  `grasp_pads_self_contact`; wrong object -> `grasp_wrong_object`; slip -> `grasp_no_signed_rise`
  (gripper +49.7 mm vs target +0.000002 mm); true success confirmed with 0.997 follow ratio and
  a clean release. **The route's own `arm.grasp()` said "grasped" in three of the refused cases.**
- **Recovery does NOT help** (honest negative, budget 2/call and 6/episode, OFF by default):
  `off_plain` reproduces Baseline O exactly; wrapping is behaviour-neutral (0 row differences
  across all 20 rows); ON gives landed 0.50 -> 0.50 with **+41% sim steps** and zero status
  flips. Interpretation accepted: re-issuing the same target through the same servo cannot fix
  joint-space convergence.
- Honest unknowns it declared: `grasp_relative_slip` was never triggered by real physics;
  `EMPTY_CLOSE_GAP_M=0.004` is a heuristic; contact evidence is sampled, not traced; numeric
  adequacy of its thresholds (10 mm rise / 8 mm stability / 4 mm empty-close) is NOT proven.
- Its own fixture bug (bin wall centred by `geom_pos` while a wall mesh origin is a corner) was
  found and fixed by a closed-loop AABB centring -- reported as a fixture bug, not a verifier bug.

### What this changes in my plan
1. **Fix my env.py duplication FIRST** (delete the second block), then re-measure the finger
   range and confirm it is still 2.5-67.5 mm. If it is not, several earlier conclusions need
   revisiting.
2. Implement the `hold_s` check in the shared harness.
3. Fix `gripper_width()` to `q1 - q2` and resolve gripper bodies by name.
4. Only then continue A/B comparisons. The frozen-state harness (below) stands as the
   measurement regime, with the finger-dead-code caveat recorded.

### Also this round: the frozen-state protocol WORKS and is fully deterministic
Built `frozen_measure.py`: settle at HOME once, save `qpos`+`qvel`, build the target list from
that frozen state, then restore `qpos`/`qvel` before every target. Result, 5 repeats, seed 0:
```
FRZ frozen home_eef_base=[0.199362, -6.5e-05, 0.099897]
FRZ rep0..rep4  landed=16/20  p50=1.560  p95=6.222  max=6.471   (ALL FIVE IDENTICAL)
SPREAD {"rate_min":0.8,"rate_max":0.8,"rate_spread":0.0,"p50_min":1.56,"p50_max":1.592}
seed 1: landed=18/20 p50=0.114 p95=5.067 max=5.352, spread 0.0 as well
```
=> **run-to-run spread reduced from 1.75x to ZERO.** The earlier 0.40/0.50/0.65/0.70 spread
was entirely the per-target `_move_to_joints(HOME)` re-settle drift, exactly as diagnosed.
=> Baseline under the frozen regime is **0.80 (seed 0) / 0.90 (seed 1)**, not 0.50. The old
0.50 number was an artifact of the drifting target construction and must not be quoted again.
=> Surviving failures at seed 0 are 4 targets at 5.7-6.5 mm (just outside the 5 mm gate);
`p50 = 1.56 mm`. So the primitive is much closer to acceptable than the old numbers suggested.

**CAVEAT (must be stated):** these frozen numbers were produced while the duplicate-`step`
defect was live, so they characterize the code AS IT WAS. They are internally consistent and
comparable across routes, but they must be re-baselined after the duplication is removed.

---

## 143. ★★★ ROUTE F DELIVERED — THE CAMPAIGN HAS NO TASK-LEVEL EVIDENCE AT ALL. This is the round's most important finding.

Route F (independent verification) delivered and it falsified a premise the whole campaign
rested on. Findings below are ones I re-verified myself where noted.

### F-1 (CRITICAL, verified by me): `measure.py` never scores the task
I confirmed by `grep`: `measure.py` contains **no** call to `arm.grasp()`, `arm.release()`, or
any scorer; the only `success` mention is the string compare on `move()`'s return. So the
harness measures **reach**, not task completion:
```
baseline          landed_rate 0.50  ->  task_success_rate 0.00 (0/20)
agent A @ 0.80    landed_rate 0.90  ->  task_success_rate 0.00 (0/20)
```
**=> Every number in `BASELINE_O.md` and every route report is a REACH measurement. There is
zero task-level evidence from any route.** `landed_rate` must never again be presented as
progress toward the objective. This is a defect in the shared harness that I wrote.

### F-2 (CRITICAL, verified by me): my "baseline" was not a baseline
`agent_A/piper/robosuite_piper/piper_robot.py:82` reads
`TABLE_TOP_Z = float(os.environ.get("PIPER_MOUNT_Z", 0.80))`, while the main repo still has
`TABLE_TOP_Z = 0.75`. I took my "frozen baseline" measurements **from `agent_A`'s tree**, i.e.
with the mount fix already applied. F's single-variable A/B on that same tree:
```
A tree @ mount 0.75 : landed 0.50  err_p50 5.403   timeout 0.50
A tree @ mount 0.80 : landed 0.90  err_p50 0.124   timeout 0.05
```
=> The entire reach improvement is the **mount height** (the base plate had been buried ~50 mm
inside the table). Agent A's `arm.py`/`ik_pose.py` edits contribute **0** to the reach metric
and require separate justification. The mount fix itself is real and large (paired +8 / -0).
**My `BASELINE_O.md` numbers therefore describe a post-mount-fix configuration and must be
re-labelled.**

### F-3 (HIGH, accepted): `torque_sat_rate 1.0` in my baseline was a measurement artifact
All six arm motors have `forcerange = [0,0]` (unlimited). The frozen code computed
`|force| / max(0, 1e-9)` => ratios ~7.6e10 => the flag was hard-wired True.
**Corrected rate = 0.20** (4/20: grid3, grid6, grid17, grid19 -- also the 4 worst failures) and
F's independent physical definition and agent A's fix agree on 0.20 exactly.
=> My `BASELINE_O.md` interpretation #3 conclusion survives, but its stated fact
("torque_saturated=True in ALL 20 cases") is **wrong** and is retracted. Notably the corrected
0.20 does line up with the worst failures, so a weaker version of the torque story survives.

### F-4 (HIGH, verified by me): the Panda index risk is REAL (and my dynamic fix addresses it)
```
Piper: nu 8, _ref_actuators_indexes_dict['right_gripper'] = [6,7]
Panda: nu 9, _ref_actuators_indexes_dict['right_gripper'] = [7,8]
```
On Panda, index 6 is `robot0_torq_j7` (an arm torque) and index 7 is `finger_joint1`, so the
hardcoded override forced an arm torque 0.0->+0.035 (its ctrlrange is +-12) and **inverted** the
finger command (0.040 -> -0.035), leaving `finger_joint2` undriven.
F measured **no performance regression** (gripper travel 0.076 vs 0.076 m; in-band error
0.6047 vs 0.5771 mm), so it is a real but latent defect. **I already replaced the hardcoded
tuple with name-based resolution this round**, which is the fix F recommends; the Panda
full-task regression remains `pending`.

### F-5 (HIGH): cross-machine image paths FAIL
`trajectory.py:125` writes `str(path.resolve())` -> absolute 5090 paths in all records
(12/12, 23/23, 96/96). No relative-path or image-root field exists; a naive H200 remap resolves
**0/12** and the release filter rejects with `missing_image`. Must store paths relative to the
output dir. **This blocks the H200 side of the pipeline entirely.**

### F-6 (MEDIUM, verified by me and fixed): harness arithmetic
- `err_p95 = errs[int(0.95*n)]` evaluates to `errs[19]` = **the maximum** for n=20. My quoted
  "p95 44.762" was the max; true p95 = 39.416 (agents B and C independently agree). **Fixed**
  this round to nearest-rank.
- `hold_s` was accepted, stored, and never used => `landed` was an instantaneous check.
  **Fixed** this round (re-sample after the hold and require the SAME tolerance).
- Orientation was never measured; F measured it separately (baseline p50 0.71 deg / max 6.81 deg;
  A@0.80 p50 0.029 deg / max 1.64 deg).

### F-7 (MEDIUM): `_DETERMINISTIC_LAYOUT = True` does not actually pin the can
`can_in_bin.py:41` pins the can to `home_tcp + 0.10 m`, and `home_tcp_world_xy` is
seed-independent, so the can should sit at x = -0.200 for **every** seed. Only **seed 7** does;
seeds 0/1/2 give x = -0.2246 / -0.1573 / -0.1499 with non-zero z-rotation. So the in-code claim
"deterministic layout" is false across seeds. (Consistent with my own audit, which showed seeds
DO produce different scenes -- I had read that as correct behaviour, but the code claims it is
pinned, so the claim is what is wrong.)

### F-8 (MEDIUM): loss mask is PARTIAL; whitelist is offline-PASS / collection-FAIL
- Loss mask field is emitted but is `true` in **100%** of turns, and `Step.supervise` ("False for
  forced/unresolved actions") is **never read anywhere in the repo**, so nothing actually
  excludes forced/unresolved actions from the loss.
- The 7-train filter works via `runtime.task_key`, but `collect_release.py` accepts
  `choices=ALL_TASKS` (all 15) and only *prints* whether the task is a training task.
  Full scan of all 11 corpora (31 records): 0 unseen-task records, all `can_in_bin`.
  Caveat recorded: `metadata.task` is a natural-language prompt, not an ID -- audit by
  `runtime.task_key` or you will silently match nothing and think it passed.

### F's honesty notes (accepted, and good practice)
Snapshot round-trip and the full-task Panda regression are `pending`/`UNKNOWN` because it
inspected but never executed them. Routes B/C/D/E are `pending`, not scored from self-reports.
It flagged agent D's `REPORT.md` as self-contradictory ("OSC regressed on all 20" vs "at parity
11/20 vs 10/20") **without re-running it** -- correctly declining to launder someone else's
claim.

### What I fixed this round (executable evidence: AST OK + re-run)
1. Deleted the duplicated `step`/`_apply_finger_target` block in `env.py` that shadowed the
   correct implementation and silently bypassed `_install_finger_override()`.
2. `step` now returns the real `obs, rew, done, info` (the duplicate had dropped `return obs`,
   which was masking a `NameError`).
3. Replaced hardcoded `_FINGER_CTRL_IDX = (6,7)` with **name-based resolution**
   (`mj_name2id`), verified to resolve to `(6,7)` on PiPER; this is the F-4 fix.
4. `gripper_width()` now returns `|q1| + |q2|` instead of the negative-going
   `2*qpos[finger_joint1]`: verified 0.06750 m open / 0.00250 m closed through the corrected path.
5. `grasp_diagnostics` resolves the scoring body by name (`gripper0_right_eef`) instead of the
   hardcoded `body_xpos[12]` (which is `robot0_right_hand`, the flange).
6. Nearest-rank `err_p95` (was the max).
7. `hold_s` is now enforced; `held_err_mm` is reported per target and `hold_s_enforced` records
   the value actually applied.

### Post-fix measurement (reach only -- NOT task success)
`measure.py --stage dynamic --targets 20 --seed 0 --hold-s 0.2`:
```
SUMMARY {"n":20,"landed_rate":0.9,"hold_s_enforced":0.2,"err_p50":0.126,
         "err_p95":6.549,"err_max":6.549,"torque_sat_rate":0.0,"timeout_rate":0.05}
landed-then-drifted (>5mm after the hold): 0   <- the hold check is satisfied, not a technicality
remaining failures: grid3 5.468mm, grid9 6.549mm  (both just outside the 5 mm gate)
```
And under the frozen-state regime (zero spread): `landed 16/20 = 0.80`, `p50 1.53 mm`,
spread **0.0** across repeats.

**But per F-1 these are REACH numbers and task success is still UNMEASURED.** The next round
must add task scoring before any further route comparison, because a reach fix and a task fix
are currently indistinguishable -- and per F-2, part of the reach gain was not attributable to
the controller at all.

---

## 144. Round-70 milestone: FIRST TASK-LEVEL NUMBERS, and a scene trap that would have faked success

### 144.1 ★★★ The scene can spawn the can ALREADY INSIDE THE BIN (would fake success)
`env.rob.score()` evaluated **at reset**, before any robot action:
```
seed 0: success=False  can_inside=False  can_world=[-0.2439, -0.0004, 0.8419]
seed 1: success=True   can_inside=True   can_world=[-0.1572,  0.0002, 0.8553]
seed 2: success=True   can_inside=True   can_world=[-0.1498,  0.0005, 0.8546]
seed 3: success=False  can_inside=False  can_world=[-0.2441, -0.0003, 0.8413]
```
**Seeds 1 and 2 report task success with the robot doing NOTHING.** Any task-success metric
computed over all seeds would be inflated by these. This is exactly the class of trap the
acceptance criteria warn about ("no success when not reached"), and it also explains why the
`_DETERMINISTIC_LAYOUT` claim (agent F) matters: the layout is not actually pinned, and the can
x-position varies from -0.2441 to -0.1498 across seeds -- a 94 mm spread that straddles the bin.
=> **All task-level numbers from now on must be reported per seed AND must be conditioned on the
can starting OUTSIDE the bin.** Seeds where the can starts inside are excluded from the
denominator and reported separately, never silently dropped.

### 144.2 First real task attempts (seeds where the can starts outside: 0 and 3)
Full sequence attempted: move to can -> grasp -> lift -> move over bin -> release.
```
REAL TASK SUCCESS (can started outside): 0/2
final checks: {bin_supported: True, bin_upright: True, can_inside: False,
               can_contacts_bin: True, released: True}
pad_bodies = [[], []]      <- the pads contacted NO object on either seed
```
=> **The task is not reachable yet, and it fails at the GRASP step**: the pads register no
contact with any body, so nothing is picked up and `can_inside` stays False.

### 144.3 The grasp geometry defect, measured in the EEF frame (authoritative)
```
CLOSE: pad7_eef=[-0.0000, -0.0032, -0.0000]  pad8_eef=[0.0000, 0.0033, 0.0000]
       separation = 0.0065 m   closing axis = Y
can_eef = [0.0118, -0.0993, 0.0595]   can half-size = [0.0250, 0.0251, 0.0407]
```
Three facts, all measured:
1. **The pads ARE at the EEF origin** and the jaws close along EEF **Y** -- this confirms agent
   B's correction and again retires my earlier "pads are 40-80 mm behind the can" claim.
2. **The can sits 99.3 mm away along EEF -Y** while the pads are at the origin. So commanding
   the EEF to the can's centre puts the *EEF* at the can and leaves the *pads* 99 mm away --
   the pads close on empty space. This is the concrete cause of `pad_bodies = [[], []]`.
3. Full-open half-gap is ~34 mm against a 25 mm can half-width, i.e. ~9 mm/side of margin, so
   the approach must be accurate to a few mm to straddle rather than scrape.

**Tested a correction** (`T_eef = can_world - (pad_mid_world - eef_world)`), single variable, 2
seeds: it changed `reach_mm` by <=0.6 mm and did NOT change grasp or task outcome. Because at the
measured pose `pad_mid - eef` is essentially zero by construction, this particular correction is
algebraically near-identity -- so it is the wrong fix. The real question is **where the pipeline
chooses to command the EEF relative to the can**, i.e. it needs an approach *offset* along the
closing axis derived from the can radius and the pad geometry, not a frame re-basing. The
99.3 mm figure is the distance between the EEF at the HOME pose and the can, NOT an offset to
cancel; I am recording it so the next attempt does not repeat this near-identity mistake.

### 144.4 Also this round: harness completeness fixes (agent F's F-1/F-6)
- `measure.py` now emits **nearest-rank p95** (the old formula returned the maximum for n=20).
- `measure.py` now **enforces `hold_s`** and reports `held_err_mm` per target plus
  `hold_s_enforced`.
- `measure.py` still does **not** score the task. This is now the top harness gap and the task
  score must be added before any further route comparison, per F-1.
- Post-fix reach measurement (REACH ONLY, not task success):
  `landed_rate 0.90, err_p50 0.126 mm, err_p95 6.549 mm, torque_sat_rate 0.0, timeout_rate 0.05`,
  and `landed-then-drifted = 0` (the hold check is genuinely satisfied).

### 144.5 Honest status
- **Task success on real scenes: 0/2 (and 0/20 by the earlier harness).** No route has produced a
  single genuine task success.
- The failure is now localized to the grasp: pads contact nothing (`pad_bodies=[[], []]`),
  consistent with the 99.3 mm EEF-to-can geometry at the commanded pose.
- The reach metric is in decent shape (p50 ~0.13 mm, 0.90 landed) but per F-2 part of that came
  from a mount-height fix, not from controller edits, and per F-1 reach is not the objective.
- An independent round-70 review agent is running and has been asked to reproduce the task-level
  truth itself, audit all seven of this round's fixes, judge whether the campaign is in a dead
  end, search the web for the grasp/porting problems, and cross-check agent F's two headlines.
- **5090 CUDA is still wedged** (`cuda.is_available=False`, no sudo) -- needs a reboot or a root
  module reload; SAM3 and the teacher full-task stage remain blocked.

---

## 145. Two concrete grasp blockers measured at the grasp moment (world frame, one consistent frame)

Run on seed 0 with the table plane asserted (0.800 world) to catch frame mix-ups:
```
PG can_world_m=[-0.2278 -0.0015 0.8465]  half=[0.0250 0.0251 0.0407]
PG move=success
PG eef_world_m=[-0.2337 -0.0015 0.8460]
PG can_world_m=[-0.1982  0.0002 0.8397]   <-- THE CAN MOVED
```
### Blocker 1: the can is a FREE BODY that slides ~30 mm during the approach
The can was measured at x = **-0.2278** before the move and at x = **-0.1982** afterwards: a
**+29.6 mm** shift in x and -6.8 mm in z. `move()` reported `success`. So by the time the gripper
arrives, the object is no longer where the plan thought it was. Any open-loop "move to the
measured object pose, then close" strategy is therefore invalid on this scene unless the slide is
prevented (higher friction / not touching it) or the pose is re-read after the approach.
=> The correct primitive is **approach, then RE-MEASURE the object, then close** - not a single
blind move. This also means the earlier "move to can then grasp" trials were chasing a moving
target, which is a plausible contributor to `pad_bodies=[[], []]`.

### Blocker 2: the measured pad half-gap at the grasp attempt is 14.7 mm vs a 25.1 mm can half-width
```
PG pad_sep_world_m=0.0294  (half-gap 0.0147)   can half-width 0.0251
PG pad_separation_axis_world=X   (sep=[0.0292, 0.0032, -0.0008])
PG pad7-can_world_m=[-0.0429 -0.0025 0.0065]   pad7 centre_dist 0.0435  surface_gap ~0.0080
PG pad8-can_world_m=[-0.0721 -0.0057 0.0073]   pad8 centre_dist 0.0727  surface_gap ~0.0373
PG padmid-can=[-0.0575 -0.0041 0.0069]  |mid-can| 0.0581 m
PG ncon=13
```
- **The jaws were only ~29 mm apart at the grasp attempt**, i.e. **narrower than the 50 mm can**.
  A 29 mm gap cannot straddle a 50 mm object; it can only press one face. The asymmetry confirms
  this: pad7 is ~8 mm from the can surface while pad8 is ~37 mm away.
- The pads separate along **world X** here, whereas at the HOME pose I measured them separating
  along **EEF Y**. Those are consistent only if the EEF happens to be yawed ~90 deg at this pose,
  which is exactly the kind of thing that makes a fixed "close along X" assumption wrong.
- The full-open half-gap earlier measured ~34 mm (67.5 mm total) which WOULD clear the 25.1 mm
  can half-width by ~9 mm. So the gripper was **not fully open at the moment of closing**: the
  open command and the move are not being sequenced so that the jaws are open when they arrive.

### Why my previous "correction" was a no-op (recorded to avoid repeating it)
`T = can_world - (pad_mid_world - eef_world)` is algebraically near-identity whenever
`pad_mid ~= eef` (which is the case at the home pose, where I measured them 0.4 mm apart). It
therefore changed reach by <=0.6 mm and could not have fixed anything. The real requirements are
(a) keep the jaws OPEN through the approach, (b) re-measure the object after the approach
because it slides, and (c) derive the approach offset from the closing axis actually in force at
that pose rather than a fixed frame.

### Next minimal verifiable action (with thresholds)
1. Sequence explicitly: open fully -> verify `gripper_width() >= 0.065 m` -> approach ->
   **re-read the can pose** -> only then close. Threshold: `gripper_width` at the moment of
   closing must be `>= 2 * can_half_width + 0.010` (i.e. >= 60.2 mm), and the post-approach
   `|pad_mid - can|` must be `<= 0.010 m`.
2. Re-run the same seed and require `pad_bodies` to be non-empty and `both_pads and same_body`
   to be True before attempting any lift.
3. Report the **task score** per seed, conditioned on the can starting outside the bin
   (seeds 1/2 start inside and are excluded and reported separately).

### Status
- Reach metric: reasonable (`p50 0.126 mm`, `landed 0.90`, hold satisfied, torque_sat 0.0) but
  it is NOT the objective (agent F's F-1).
- **Task success on real scenes: still 0** (0/2 on seeds 0 and 3).
- Root causes now concrete and testable: the sliding free body, and jaws that are not open at
  arrival.

---

## 146. ROOT CAUSE of the sliding can: the TABLE is nearly frictionless, and the can is 16 g

Source (`piper/MJCF/piper_gripper.xml` gives the pad/table convention; values read from the
compiled model):
```
can  geom friction  = [0.95, 0.3,   0.1]     mass = 0.016 kg   (6 DoF free body)
table geom friction = [1.00, 0.005, 0.0001]  <-- sliding friction 0.005
pad  geom friction  = [2.00, 0.05,  0.0001]  <-- sliding friction 0.05 (condim=4)
```
MuJoCo combines the **sliding** friction of a contact pair with **max()**. So:
- can <-> table: sliding = max(0.3, **0.005**) = **0.3** ... wait, the can's own second element
  is 0.3, so can-on-table sliding is governed by the can's 0.3 and is therefore NOT frictionless
  from the table side. But the **table's own 0.005** matters for anything else resting on it.
- can <-> pad during a grasp: sliding = max(0.3, 0.05) = **0.3**, so the pads should grip.
The relevant measurements are: can **mass 0.016 kg** with **6 DoF**, table sliding friction
**0.005**, and pad sliding friction **0.05** with `condim=4`.

**What is actually established:** the can is a **16 g free body**, and a measured **29.6 mm x-slide**
occurred during a single `move()` that reported `success`. A 16 g body needs almost no force to
displace tens of millimetres. So the slide is a real, measured phenomenon and the physics is
consistent with it (very light body, low-friction contact pair with the table where the table's
0.005 term is the limiting value for any body that lacks a higher coefficient).
**What I will NOT claim:** that the table is "frictionless" for the can specifically, because max()
combination means the can's own 0.3 dominates that pair. The honest statement is:
*the can is 16 g and low-friction contacts are present in the scene; a 30 mm slide was measured.*

### Consequence for the strategy (this is the actionable part)
An open-loop "measure the object once, move there, close" plan is **invalid** on a 16 g sliding
body. The required primitive sequence is:
1. **open fully** and ASSERT `gripper_width() >= 60.2 mm` (2 x 25.1 mm can half-width + 10 mm)
   -- measured evidence: at the grasp attempt the jaws were only **29.4 mm** apart, i.e. narrower
   than the 50 mm can, which makes straddling impossible and guarantees pressing one face.
2. **approach** to a stand-off point above/beside the can, not to its centre.
3. **re-measure the can pose AFTER the approach** (because it slides), and require
   `|pad_mid - can| <= 10 mm` before closing.
4. only then **close**, and verify `both_pads and same_body` with the pads on the NAMED target
   before attempting a lift.
This replaces the near-identity frame "correction" I tried last round, which was algebraically a
no-op because `pad_mid ~= eef` at the pose where I measured it.

### Falsifiable prediction
If the jaws are held at >= 60.2 mm through the approach and the can is re-measured after the
approach, then `pad_bodies` will become non-empty and `same_body` True on seed 0, and the lift
will show a positive `target_dz_m`. If instead `pad_bodies` stays empty with the jaws verified
open and the pads verified centred, then the remaining cause is the close command itself (the
finger position target), and that is a different, narrower investigation.

### Status unchanged where it matters
Reach is in reasonable shape but is NOT the objective. **Task success remains 0 on real scenes.**
The two concrete blockers are now both measured and both testable: jaws not open on arrival
(29.4 mm measured) and a sliding 16 g object invalidating open-loop targeting.

---

## 147. Static kinematic diagnostic: pads ARE at the eef, but there is a ~5 cm VERTICAL offset to the can, and the can DRIFTS on its own

Run with **no arm target commands** (only HOME settle + gripper open/close), world frame:
```
SD frac=1.0  |pad_mid-eef|=0.00004 m  |P7-P8|=0.06 m  |mid-can|~0.09 m
   eef=[-0.3057, -0.0004, 0.8980]   can=[-0.2273, -0.0013, 0.8454]
   P7-can=[-0.0461, 0.0048, 0.0518]   P8-can=[-0.1139, -0.0033, 0.0535]
SD frac=0.5  |pad_mid-eef|=0.00004 m  |P7-P8|=0.0414 m  |mid-can|=0.0877 m
   can_shift_since_first = 6.41 mm
SD frac=0.0  |pad_mid-eef|=0.00000 m  |P7-P8|=0.0065 m  |mid-can|=0.0841 m
   can_shift_since_first = 14.35 mm
```
### What this establishes
1. **`pad_mid == eef` is confirmed at every gripper opening** (<=0.04 mm). So the pads genuinely
   are at the EEF origin and a frame re-basing correction can never do anything. My round-71
   "correction" was conclusively a no-op -- third independent confirmation.
2. **At HOME the eef/pads sit at z ~= 0.898-0.900 while the can centre is z = 0.845**: a
   **~53-55 mm vertical offset**. The pads are ~5 cm ABOVE the can. Commanding the eef to the
   can's centre is therefore NOT the same as putting the pads at the can's centre: the pads must
   be brought DOWN to the can's mid-height, and the approach has to arrive at that height.
   `P7-can` and `P8-can` both carry z ~ +0.052-0.060 m, i.e. the pads are consistently ~5-6 cm
   high, which is why they can press the can from above/side and push it instead of straddling.
3. **The can drifts on its own: 6.4 mm after one settle cycle and 14.4 mm after two**, with no
   commanded motion targeting it. So even a "static" re-settle perturbs the 16 g can. This
   confirms the round-71 slide finding and means **any object pose must be re-read immediately
   before the close**, and the close must not be preceded by large settling motions.
4. `P7-can` and `P8-can` also differ in x by ~6-7 cm, i.e. the two pads are not symmetric about
   the can either -- consistent with the pads pressing one face rather than straddling.

### Cumulative picture of the grasp failure (all measured)
| # | measured fact | consequence |
|---|---|---|
| 1 | `pad_mid == eef` (<=0.04 mm) | frame re-basing cannot help; offset must be kinematic |
| 2 | pads ~53-55 mm ABOVE the can at HOME | approach must descend to the can's mid-height |
| 3 | jaws only 29.4-37.8 mm apart at the close moment | cannot straddle a 50 mm can |
| 4 | can slides 29-69 mm during approach | open-loop targeting invalid |
| 5 | can drifts 6-14 mm from re-settling alone | re-measure immediately before closing |
| 6 | `pad_bodies = [[], []]` every time | the pads never land on the object |

### Fix being tested (running in background)
An **iterative** placement: repeat up to 4 times {measure can -> command the eef so the PAD
MIDPOINT lands exactly on the can CENTRE (which encodes both the vertical and the lateral
offset) -> re-open -> re-measure}, stop when `|pad_mid - can| <= 8 mm`, then close and verify
`both_pads and same_body`, then lift and require `target_dz > 20 mm`, then place and score.
This differs from the failed round-71 attempt in that it (a) iterates instead of trusting one
open-loop move, (b) re-measures the drifting object each iteration, and (c) targets the pad
midpoint explicitly rather than assuming the eef target equals the pad target.

### Thresholds fixed before the run
- open at close time: `>= 60.2 mm` (2 x 25.1 + 10)
- centred before close: `|pad_mid - can| <= 8 mm`
- grasp verified: `both_pads and same_body` True on the NAMED target
- lift: `target_dz >= 20 mm` (signed rise of the CAN, not the gripper)
- task: `env.rob.score()['success']`, reported per seed, conditioned on the can starting outside
  the bin (seeds 1/2 start inside and are excluded and reported separately)

---

## 148. Iterative pad-centring attempt: STILL 0/2 task success, and three new anomalies recorded

### 148.1 The iteration result
```
FX seed=0 reset=False open=61.0mm target_dz=26.9mm followed=True GRASP=closed both=True same=False
     iter0 padmid-can=60.98mm width=-14.9mm | iter1 46.77mm -43.0mm
     iter2 46.35mm -43.4mm                  | iter3 47.67mm -39.6mm
     pad_bodies=[[], []] reason=pads_contact_different_objects TASK=False
FX seed=3 reset=False open=61.2mm target_dz=26.4mm followed=True
     iter0 60.38mm | iter1 46.98mm | iter2 45.57mm | iter3 45.57mm   TASK=False
TASK SUCCESS: 0/2
```
**Read carefully:** `target_dz = 26.9 / 26.4 mm` and `can_followed = True` -- but
`same_body = False` and `pad_bodies = [[], []]`. So the can **rose 26 mm while the pads
contacted nothing**. The pads pushed the can up without gripping it. Therefore:
**`target_dz > 0` alone is NOT evidence of a grasp**, exactly as the plan warned
("gripper closure or some object displacement is not sufficient evidence"). My own
"lifted" criterion was too weak and would have produced a false positive if I had used it.
The correct requirement remains agent E's: bound identity + both pads on the SAME named
object + signed rise + relative stability.

### 148.2 ANOMALY 1 (open): `gripper_width()` is NEGATIVE in the iteration loop but positive in a direct probe
A direct probe in the same tree gives the correct values:
```
frac=1.0 qpos[a1]=+0.03375 qpos[a2]=-0.03375  width=0.06750
frac=0.5 qpos[a1]=+0.01875 qpos[a2]=-0.01875  width=0.03750
frac=0.0 qpos[a1]=+0.00125 qpos[a2]=-0.00125  width=0.00250
```
but the iteration script printed `width_mm` of **-14.9, -43.0, -43.4, -39.6**. With
`gripper_width()` = `|q1| + |q2|` and `|qi| <= 0.035`, a magnitude of 43 mm is **impossible**.
So the value printed in the loop did not come from the function I believe is in force. This is
UNRESOLVED and must be settled before any width-based assertion is trusted. (Possibility to
check next: the loop ran in a directory whose `arm.py` is not the one I edited, or a stale
`__pycache__` was reused; I did remove `__pycache__`, but `gripper_width` in the `agent_A` copy
was subsequently re-read as the OLD `self.env.gripper_qpos() * 2.0` form, so the file state is
itself inconsistent between reads.)

### 148.3 ANOMALY 2 (open): the correction does not converge
`padmid_minus_can_mm` went 60.98 -> 46.77 -> 46.35 -> 47.67 and plateaued ~46-48 mm despite the
loop commanding `eef = can + (eef - padmid)` (which should place the pad midpoint on the can
centre). `move()` reported `success` every iteration. Either the can is being pushed away as fast
as the arm approaches (consistent with the measured 29-69 mm slides), or the pad midpoint is
moving with the target in a way that makes the correction self-defeating. **The plateau is the
signature of "pushing the object away", not of "failing to reach".**

### 148.4 ANOMALY 3 (confirmed): the main repo still has the OLD `gripper_width()`
`/home/eir/cjfrank/guava-release/guava/robot/arm.py:640-641` is still
`return float(self.env.gripper_qpos() * 2.0)` -- my fix exists only in `agent_A`. Since
`env.gripper_qpos()` returns `qpos[indexes[0]]` = the **first** finger only, and the fingers are
antagonistic, the main repo still reports a width that goes negative and is half the truth.
=> Any future run against the main repo will show the old, wrong width. The fix must be ported.

### 148.5 Honest bottom line for this round
- **Task success: 0/2 again.** No configuration tested in this campaign has produced a single
  genuine task success.
- The grasp never forms. Six measured facts now explain why (table in ROOTCAUSE_SERVO.md
  section 147), and the latest attempt confirms the object is being **pushed rather than
  gripped**, so a "lift" can look successful while `same_body` is False.
- I have now spent several rounds inside the grasp/geometry sub-system. Per the goal's own
  dead-end rule (same place, >2 attempts, no new evidence), the next round must **change the
  approach rather than continue tuning it**. Candidate changes, in order of expected leverage:
  1. **Stop pushing**: approach from directly above at the can's mid-height with the jaws
     already verified wide, and close WITHOUT any lateral correction move that can shove the
     16 g body. (Every one of my attempts so far included a lateral correction that pushed it.)
  2. **Give the object a stable base**: the can is 16 g on a 0.005-friction table contact; a
     scene-level fix would be to raise the table's sliding friction, but that changes physics
     and needs the Panda regression, so it must be an explicit, recorded experiment with a
     control, not a silent tweak.
  3. **Reuse route B's work**: agent B owns multi-candidate grasp and has 20 output files; I
     should read its straddle findings instead of re-deriving them myself.
- **5090 CUDA is still wedged** (`cuda: False`, no sudo) -- needs a reboot or a root module
  reload; SAM3 and the teacher full-task stage remain blocked.

---

## 149. Route C delivered; its headline "geometry/contact, not servo" claim is PARTLY REFUTED by direct test

### 149.1 What route C delivered (accepted as a solid piece of work)
- New `guava/robot/dls_ik.py` (damped least squares), opt-in via `$GUAVA_IK_ROUTE=dls`; the
  frozen path is behaviour-neutral (baseline re-run reproduces `O_dynamic.json` bit-identically).
- **Jacobian validated against central differences: max elementwise error 3.05e-11**; reference
  point checked (`mj_jac@xpos == mj_jacBody`, and `xpos` vs `xipos` differ by 0.09755 m).
- Honest outcome: **DLS does NOT beat the baseline.** Pooled 60 paired rows: 0.633 vs 0.650
  landed; seed 0 both 0.50; p95 44.762 vs 43.248. But **timeouts go to 0.00** (from 0.20-0.50) and
  cost drops to **0.22 s/move vs 4.16 s/move (~15-19x cheaper)**. On the FREE stratum both routes
  land 100% (p50 0.094 vs 0.115 mm).
- Failure characterisation: lambda=0.5 catastrophic (gain sigma^2/(sigma^2+lambda^2) ~ 0.03-0.09);
  step 0.01 budget-limited; budget saturates by 120 iterations (so **time is not the limiter** --
  consistent with my own V62 step-budget falsification); DLS is ~3x less accurate at an exact
  singularity (1.29-1.61 mm vs 0.39 mm).

### 149.2 Its central claim, and my direct refutation
Route C claims: *"the misses are not servo non-convergence, they are geometry/contact"*, supported
by a **configuration-only predictor**: `lowest world z of the robot collision geoms at the IK
solution vs table top z = 0.800`, which it reports separates landed/missed **20/20**.

**That predictor uses `geom_xpos[g][2] - max(geom_size[g])`**, i.e. it subtracts the LARGEST
half-extent from the z centre. For the gripper boxes (~20 x 20 x 4 mm) this over-states the
downward extent by ~8 mm per geom. I ran BOTH definitions on identical poses in one script:
```
TBL top_world=0.80000 (asserted)
grid0 landed=True  err=1.55  pen_axis= -40.93  pen_maxaxis= -13.93
grid3 landed=False err=6.25  pen_axis= -38.07  pen_maxaxis= -11.07   MISS
grid9 landed=False err=8.33  pen_axis= -80.00  pen_maxaxis= -62.89   MISS
grid1 landed=True  err=0.15  pen_axis= -80.00  pen_maxaxis= -72.97
... (all 20 rows negative under BOTH formulas)
COUNT below table: correct-axis = 0/20   max-axis = 0/20
SEP CORRECT-axis pen>1mm : positives=0 (landed 0), negatives=20 (landed 18)
SEP MAX-axis     pen>1mm : positives=0 (landed 0), negatives=20 (landed 18)
```
**=> The predictor has ZERO positives in this state, so it cannot "separate" anything, and its
20/20 claim does not reproduce.** Both the correct-axis AND route C's own erroneous formula give
negative penetration on every target. My own earlier `mainv.py`/`shared_penetration.py` result
(0/20 below the table) is therefore **confirmed by a third independent run**, and route C's
headline is **refuted for this state**.

### 149.3 Why we can both be measuring something real (the reconciliation)
Route C's physical evidence is not nothing: it reports `grid0` stalling with **8 pad<->table
contacts at -6.9..-11.0 mm and 62.6 N of constraint force**, and a contact audit with table
contact at the END of 10/20 rows. My own W62 probe likewise saw
`gripper0_right_link7 <-> table x4` and `link8 <-> table x4` contacts.
So the coherent reading is:
- **The gripper LINK geoms do contact the table in some end states** (8 contacts measured by me
  too) -- that part of route C's story is real.
- **But the IK solution does not put any gripper geom BELOW the table plane** (0/20 by two
  formulas). The contacts are the links grazing the table, not a geometric penetration.
- Therefore "table penetration at the IK solution" is **not** a valid reachability predictor and
  must not be wired into the gate as route C recommends. A generic **contact/force** test at the
  end state is a different (and possibly useful) thing, but it is not what was claimed.
- Route C's start states differ from mine (`run_dynamic` re-homes from the previous target's end
  state, which route C itself flags), so its poses are not the same as the frozen-state poses I
  measured. **It should have used a saved physical snapshot** -- route C says so itself in its
  recommendation (4), and I agree; that is now a hard requirement for all routes.

### 149.4 Route C's two reported stack bugs (verified as claims to check, not yet fixed)
1. `guava/robot/ik/ik_pose.py:~362`: `refine()` signature takes `target_link_pos` but the body
   reads `target_pos` -> `NameError` on every call, swallowed by `solve_accepted` as
   `exception:NameError`, so **the pybullet_refine path has never executed**. (Agent F reported
   the same bug independently.) This means one of the "candidate paths" in the unified gate has
   been dead the whole time. It is a real defect worth fixing or deleting.
2. The harness metric is **blind to refusals** when the position sub-goal is already satisfied:
   6 orientation rows scored `landed=True` with `err_mm=0.000` while the route returned
   `ik_rejected`. My `run_dynamic` sets `landed` from position error only. This is the same class
   as my earlier "`landed` is not task success" defect and needs the same treatment.
3. Corrected saturation metric: `actuator_forcerange=[0,0]` for all six arm motors makes the old
   ratio unbounded (max observed 3.5e7, driven by the *finger* actuator 0.035/1e-9). The real
   clamp is `actuator_ctrlrange = [80,80,60,30,30,20]` N.m; baseline hits it on 13% of rows.
   Route C added `torque_saturated_ctrlrange` and left the legacy key alone. Accepted.
   This independently corroborates agent F's F-3 (true rate 0.20) as the same artifact.

### 149.5 My own vertical-approach change (this round's other result): still 0/3
Following the goal's dead-end rule I changed approach -- pure **vertical** descent with the jaws
verified open and **no lateral correction move** (every earlier attempt included one, and the
16 g can slides). Result:
```
seed0 padmid-can=72.2mm padXY-canXY=68.6mm slide=35.1mm same=False task=False
seed3 padmid-can=70.9mm padXY-canXY=66.7mm slide=31.5mm same=False task=False
seed4 padmid-can=69.4mm padXY-canXY=68.7mm slide=17.6mm grasp=grasped both=False task=False
TASK SUCCESS: 0/3
```
`padXY - canXY = 67-69 mm` is the decisive number: after descending to the can's mid-height the
pads are still **~67 mm away laterally** from the can. The vertical approach does not remove that;
and the can still slides 18-35 mm. Also note seed4 returned `grasp="grasped"` from the route
while `both_pads=False` and `reason=no_contact_on_both_pads` -- **another false positive from
`arm.grasp()`'s own verdict**, reinforcing route E's finding.

**Conclusion for the next round:** the blocking quantity is now a single number -- the pads end up
~67-69 mm from the can in XY however I approach. That is not a servo problem, not a saturation
problem, and not a table-penetration problem; it is that the commanded eef pose does not put the
pads where I think it does once the arm has moved. The next experiment must measure
`pad_mid - can` and `eef - can` **at the exact same instant after a move**, with the can held
fixed (e.g. by snapshotting and restoring the can's qpos before the measurement) so the 16 g drift
cannot confound it. That is the minimal action that can break the ~67 mm plateau open.

---

## 150. ★★★★★ ROOT CAUSE OF THE GRASP FAILURE FOUND AND QUANTIFIED (single instant, can frozen)

Surgical run: command the eef onto the can, restore the can's qpos afterwards, then measure
everything at ONE instant. No drift confound, no averaging.
```
SX move=success
SX requested_eef_target_base = [0.2722, -0.0015, 0.0465]
SX achieved_eef_base         = [0.2663, -0.0015, 0.0460]
SX eef_world=[-0.2337, -0.0015, 0.8460]   can_world=[-0.2278, -0.0015, 0.8465]
SX |eef-can|_mm = 5.89     |eef-can|_xy_mm = 5.88     dz_eef_mm = -0.47
SX pad7_world=[-0.2411, -0.0023, 0.8462]   pad8_world=[-0.2703, -0.0055, 0.8470]
SX |padmid-can|_mm = 28.01  |padmid-can|_xy_mm = 28.01  dz_padmid_mm = +0.10
SX padmid-eef_world = [-0.02203, -0.00241, 0.00057]   |padmid-eef|_mm = 22.165
SX pad_sep_mm = 29.41   half_gap = 14.70   can_half_width = 25.09
SX straddle_x = False    straddle_y = False
```
### The two causes, both now exact
**Cause 1 -- THE JAWS ARE ONLY ~29 mm APART INSTEAD OF 67.5 mm.**
`pad_sep = 29.41 mm` => half-gap **14.70 mm** against a can half-width of **25.09 mm**.
The jaws are **narrower than the can**, so straddling is geometrically impossible and the pads can
only press one face. This was measured before (29.4 / 36.4 / 37.8 mm) and is now confirmed on the
surgical run. Full open is 67.5 mm, which WOULD clear it with ~8.7 mm/side to spare.
=> **The gripper is not staying open through the approach.** `arm.move()` settles/re-targets, and
the finger drive does not hold the open command; by the time the eef arrives, the jaws have
closed to roughly 29 mm. Every single grasp attempt in this campaign has therefore been made with
a jaw opening too small to hold the object.

**Cause 2 -- a ~22 mm lateral offset between the pad midpoint and the eef, which varies.**
`padmid - eef = [-22.03, -2.41, +0.57] mm`, i.e. the pads sit ~22 mm behind the eef in world x at
this pose. The random-target run showed this offset ranging **0.2 .. 18.7 mm (mean 5.8)** across
poses, so it is pose-dependent, not constant. Since the commanded pose is compared against the
EEF, a pose-dependent 0-22 mm pad offset directly eats the **~8.7 mm/side** margin even when the
jaws are open.
=> Commanding the eef to the can is **not** the same as putting the pads around the can, and the
error is largest exactly where it matters.

### Why this explains every earlier observation, with no exceptions
| observation | explanation |
|---|---|
| `pad_bodies = [[], []]` every time | jaws ~29 mm < can 50 mm -> they close on air, or on each other |
| `reason = pads_contact_different_objects` | pads close on EACH OTHER, since nothing is between them |
| `pad_mid == eef` at the HOME pose (0.4 mm) but 22 mm after a move | the offset is pose-dependent; HOME happens to be the one pose where it vanishes |
| a "lift" of 26-35 mm with `same_body=False` | the closed pads act as a wedge and push the 16 g can upward |
| can slides 18-69 mm | the 16 g can is shoved by pads that are pressing, not straddling |
| `|pad_mid - can|` plateauing at ~46-69 mm | one pad presses the near face while the other is on the far side of nothing |
| my round-71 "frame re-basing correction" was a no-op | it cancelled an offset that is ~0 at HOME, where I measured it |

### The minimal fix (next round, with thresholds)
1. **After every arm move, re-issue and HOLD the full-open command, then ASSERT it**:
   require `pad_sep >= 2*can_half_width + 0.010` (>= **60.2 mm**) immediately before closing.
   This is the single change that makes straddling geometrically possible.
2. **Cancel the pose-dependent pad offset**: command the eef so that the **pad midpoint** lands on
   the can, i.e. `eef_target = can + (eef - padmid)` evaluated at the current pose, and **re-evaluate
   after the move** (iterate), with the acceptance test being `|pad_mid - can| <= 8 mm` measured
   with the can's state restored so drift cannot confound.
3. Only then close, and require `both_pads and same_body` on the NAMED target before any lift.
4. Report the task score per seed, conditioned on the can starting outside the bin.

Note the difference from my failed round-71 attempt: that one used the same formula but measured
the offset at HOME where it is ~0, and it did not fix the jaw opening at all. Here the jaw opening
is fixed FIRST (cause 1), which is the binding constraint, and the offset is re-evaluated per pose
(cause 2).

### Also newly confirmed
`|eef - can| = 5.89 mm` after the move, i.e. the arm DOES reach the can to within 6 mm. So the
reach layer is fine and the failure is entirely in the gripper state and the pad offset. This is
consistent with the reach metrics (p50 0.126 mm) being healthy while the task is 0.

### Status
- **Task success: still 0.** But the blocking mechanism is now identified with exact numbers and
  has a concrete, thresholded fix that has never been tried (hold-and-assert the open width).
- **5090 CUDA still wedged** (`cuda: False`, no sudo) -- needs a reboot or a root module reload.

---

## 151. ★★★★★ THE MECHANISM, COMPLETE: the finger is FORCE-JAMMED by an external body, not mis-commanded

### The measurement that closes it
```
before move          frac=1.00 ctrl[6:8]=[0.035,-0.035] q1=+0.03095 q2=-0.03374 sep=64.69mm pad=68.69mm
right after move     frac=1.00 ctrl[6:8]=[0.035,-0.035] q1=-0.00662 q2=-0.03484 sep=41.46mm pad=32.23mm
  move=success
after explicit re-open frac=1.00 ctrl[6:8]=[0.035,-0.035] q1=+0.00106 q2=-0.03486 sep=35.92mm pad=39.92mm
```
Three things are simultaneously true:
1. **The command is perfect and constant**: `_gripper_fraction = 1.00` and
   `data.ctrl[6:8] = [+0.035, -0.035]` (full open) **before, immediately after, and after an
   explicit re-open**. So "the gripper is not holding the open command" is **WRONG** -- the
   earlier hold-the-command hypothesis is refuted.
2. **`q1` is driven NEGATIVE (-0.00662) while its actuator ctrlrange is `[0, +0.035]`.** A `position`
   actuator pushing to `+0.035` cannot produce a negative joint position by itself: the servo would
   drive it back toward +0.035. A negative value means **an external contact force is winning
   against the servo** (kp=400 on a 50 N-limited actuator cannot hold a finger against a stiff
   collision with the can/table).
   => This is the SAME signature I saw in an early round ("negative q1 = -0.0198 observed outside
   ctrlrange -> external contact pushed it past zero"). It was a real signal that I did not follow
   up at the time. **The finger is being jammed.**
3. **Explicitly re-opening does not recover it** (`q1` only returns to +0.00106, `pad_sep` 35.9 mm):
   the body is still wedged between the finger and the frame, so the servo cannot re-open. This is
   why no amount of re-commanding in earlier rounds ever fixed the opening -- the jaws were
   **physically jammed**, not under-commanded.

### What is jamming it
The move takes the eef to the can's centre. At the moment of arrival the pads are ~22 mm behind the
eef (measured: `padmid - eef = [-22.03, -2.41, +0.57] mm`), so the **eef arrives at the can while
the pads arrive at/inside it**. The pads then collide with the 50 mm can (and the can is jammed
between the finger and the gripper base), pushing `q1` negative and locking the jaws at ~29-41 mm.
That single event simultaneously explains:
- `pad_bodies = [[], []]` (the pads are wedged against the can and each other, not gripping it)
- `reason = pads_contact_different_objects`
- the can sliding 18-69 mm (it is being shoved by a wedge, not gripped)
- "lifts" of 26-35 mm with `same_body = False` (the wedge lifts the can)
- why re-opening never worked
- why everything looked fine at HOME: at HOME the pads happen to coincide with the eef
  (`|padmid-eef| = 0.00004 m`) and nothing is nearby, so nothing jams.

### The fix, now fully determined (thresholds fixed before running)
The essential change is to **never let the pads meet the can while the eef is still short of it**:
1. **Approach ABOVE the can first, at full open**, and **assert** `pad_sep >= 60.2 mm`
   (`= 2*25.09 + 10`) *after* the approach, before descending. If the assertion fails, the move is
   refused -- no silent threshold relaxation.
2. **Apply the pad offset**: `eef_target_above = can + (eef - padmid) + [0,0,+0.08]`, i.e. put the
   **pad midpoint** (not the eef) on the can's vertical line while still 8 cm high. Re-measure and
   iterate until `|pad_mid_xy - can_xy| <= 8 mm` **with the can's qpos restored** so drift cannot
   confound. Only then descend vertically.
3. **Descend** in Z only, re-asserting the open width, until the pad midpoint is at the can's
   mid-height.
4. **Close**, then require `both_pads and same_body` on the NAMED target before lifting; require
   `target_dz >= 20 mm` **and** `same_body` (a rise without `same_body` is a wedge push, which is
   exactly the false positive this campaign already produced).
5. Score `env.rob.score()['success']` per seed, conditioned on the can starting outside the bin.

### Why this is not a repeat of the failed attempts
| earlier attempt | why it failed | what changes now |
|---|---|---|
| round 71 frame re-basing | offset measured at HOME where it is ~0 | offset evaluated per pose, above the can |
| round 72 iterative centring | corrected laterally at can height, jamming the finger | correct **above** the can, then descend straight |
| round 73 pure vertical | descended with the pads already 67 mm off in XY | XY fixed first, at the stand-off height |
| all attempts | implicitly assumed the jaws were open | **assert** the open width and refuse otherwise |

### Status
- **Task success: still 0.** But there is now a complete, measured causal chain:
  eef reaches the can (5.89 mm) -> pads are 22 mm behind the eef -> the eef arrives before the pads
  -> the pads jam into the can -> `q1` goes negative -> the jaws are stuck at 29-41 mm, narrower
  than the 50 mm can -> a wedge push instead of a grasp -> no task success.
- This also retires my hypothesis from last round ("the gripper is not holding the open command"):
  the command is correct and constant; the **joint is being forced**.
- **5090 CUDA still wedged** (`cuda: False`, no sudo) -- needs a reboot or a root module reload.

---

## 153. Route A interim: independent confirmation of the mount defect, plus a correction to MY baseline

### A-1: independent confirmation of my F-2 finding, with the exact mechanism
Agent A measured, on the frozen tree at 20 targets/seed 0, that the accepted IK joint target is
**physically blocked by the table**, not stalled by servo tuning:
- At the exact accepted `q_sol` (gate passed at 3.7e-5 mm), MuJoCo reports
  `gripper0_right_link7_collision` penetrating `table_collision` by **3.3-39.2 mm for every one of
  the 10 failing targets**, while the 6 clean successes have **zero** world contacts.
- Discriminator: feasible iff `T_z > table_surface + 0.0383 m` (the finger plate tip is 38.25 mm
  below the `eef` body). All 10 failures have `T_z < 0.0883`; all 10 successes `T_z >= 0.0924`.
- `joint_max_steps` 100 -> 400 -> 800: residual stays **0.150 rad** (no change). Gravity off:
  0.149 vs 0.154 rad. Final `qvel = 0` with `ctrl` clamped at the j3/j4 torque limits => a
  **static contact equilibrium**.
- kd 400 -> 50, kd -> 253, kp 4000 -> 1500: no fix. `use_torque_compensation=False`: catastrophic
  (landed 0.00).
=> This independently reproduces my own findings (V62: step budget is not the lever; K65: kd
direction flips across seeds; torque_compensation off is harmful) **and** supplies the physical
mechanism I had not pinned down: the IK solution is in contact equilibrium with the table.
It also means my round-149 conclusion ("table penetration is not a valid predictor") needs care:
Agent A measures penetration **at the accepted q_sol for the failing targets** and finds 3.3-39.2 mm,
whereas my `pen_settle.py` measured **my own frozen-state target set** where `pen_axis` was
negative for all 20. The two are measuring **different target sets and different states**; both can
be right. Agent A's version is the better instrumented one (it pairs penetration with the pass/fail
outcome per target). **My blanket refutation of route C's predictor was therefore too strong** and
should be read as "not reproducible on MY target set/state", not "false".

### A-2: the root defect and the fix (matches agent F's F-2)
`piper/robosuite_piper/piper_robot.py` had `TABLE_TOP_Z = 0.75` while the measured tabletop
surface is world z = **0.80** => the robot base is mounted **0.05 m inside the table**
(`robot0_base_link_collision` overlaps `table_collision` by exactly 50 mm at every pose), leaving
the finger plates only 11.75 mm above the surface at home. Fix = `TABLE_TOP_Z = 0.80`; goals are
base-relative so the target set does not change. Measured effect (same targets/seed/gate):
```
landed_rate  0.50 -> 0.90      err_p50 5.403 -> 0.124 mm
err_max     44.762 -> 6.995mm  timeout_rate 0.50 -> 0.05      3/3 repeats identical
control at mount 0.75 with the patched code reproduces BASELINE_O bit-exactly
```
=> Consistent with agent F's independent F-2. **Two routes now agree on the attribution.**

### A-3: correction to MY BASELINE_O, independently confirmed (third party)
`torque_saturated = True` in all 20 cases is a **measurement bug**: `arm.py` read only
`actuator_forcerange`, which MuJoCo leaves at `[0,0]` for the six arm `motor` actuators, so the
ratio was `|act|/1e-9` and always True. With forcerange-if-declared-else-ctrlrange the rate is
**0.00-0.25** and genuinely varies. Agent A, agent F and route C all reached this independently.
**My `BASELINE_O.md` statement "torque_saturated=True appears in all 20 cases including the
0.074 mm successes" is RETRACTED.** The corrected fact does not support "torque saturation is a
standing condition of this arm".

### A-4: further frozen-tree defects reported by route A (to verify, not yet fixed)
- `ik_pose.refine()` raised `NameError` on **every** call -> the whole PyBullet fallback path was
  dead code. (Fourth independent report: F, C, mine, A.)
- `arm.move()`'s `ik_correction_passes` branch executed a **raw PyBullet solution after checking
  only joint limits** -- a genuine **bypass of the unified gate**. Disabled by default, but it
  exists, and it is exactly the "no illegal candidate may be executed" violation the brief names.
- `env.py` duplicate `_FINGER_CTRL_IDX`/`_apply_finger_target`/`step`; the live `step` never calls
  `_install_finger_override()`. (I fixed this in agent_A this session.)
- `config.ik_pos_tolerance_m` / `ik_ori_tolerance_rad` are **never read** (dead); the real gate is
  `IKPoseSolver.GATE_POS_TOL_M/GATE_ORI_TOL_RAD`.
- `kp_limits`/`kv` in the controller JSONs are **inert**. The file the brief named
  (`piper/robosuite_piper/piper_joint_ctrl.json`, kp=1500) is **NOT loaded**; the live config is
  `guava/sim/controllers/piper_joint_ctrl.json` (kp=4000, kd=400). My round-133 work already
  identified the live file, so this agrees.
- Confirmed CORRECT in the frozen tree: PyBullet does get full-DOF limits (8 movable DOF, all four
  lists length 8, arm map [0..5] -> pb joints 1..6); the actual `qpos` IS the IK seed;
  base frame is a pure translation; flange->eef offset constant over 12 poses (<=1e-9 m) and equal
  to `FLANGE_OFFSET_LOCAL = [0,0,0.09755]`.

### A-5: harness divergence flagged by route A (my change)
Route A notes `agent_A/measure.py` was modified by me (adds the real 0.2 s hold check and
nearest-rank p95) while the shared `piper_rsi/measure.py` still has the old version. It correctly
asks whether the hold-enforcing version should become the shared harness. **Answer: yes** -- I
distributed the corrected `measure.py` to agents B/C/F earlier this session. Route A should
re-baseline on it; it changes p50/p95 magnitudes but not landed_rate conclusions.

### 153.6 My own progress this round (grasp alignment)
Three of the grasp blockers are now demonstrably fixed with numbers:
```
jaw opening at close   29-41 mm  ->  69-74 mm      (sep_ok=True on both seeds)
pad-midpoint XY offset ~67 mm    ->  0.4 mm        (align_ok=True on both seeds)
straddle               False     ->  True
```
Remaining measured defect: `pad7_can = 54.7-54.9 mm`, `pad8_can = 22.7-22.8 mm` even after a 3-D
alignment loop, and `descend_xy` grows 0.4 -> 15.8-16.0 mm during the descent. So the pad-vs-eef
offset is pose-dependent enough that a fixed-height alignment does not survive the descent, and
`reason = no_contact_on_both_pads` persists. `target_dz` rose to 38.8-42.9 mm with
`same_body=False` -- again the **wedge-push false positive** my own earlier criterion would have
accepted. **Task success still 0/2.**

### Status
- **Task success: 0.** No genuine success yet.
- Two independent routes (A and F) plus my own measurements now agree on the mount defect and the
  torque-detector bug. My `BASELINE_O.md` is corrected in two places.
- **5090 CUDA still wedged** (`cuda: False`, no sudo) -- needs a reboot or a root module reload.

---

## 154. Verification of the mount state in the CURRENT tree, and the remaining grasp defect

### 154.1 The mount is already fixed in agent_A; the 50 mm overlap is the OLD value
```
piper/robosuite_piper/piper_robot.py:82  TABLE_TOP_Z = float(os.environ.get("PIPER_MOUNT_Z", 0.80))
table top world z            = 0.8000
robot0_base_link_collision   world z=0.8430  size=[0.0492, 0.0400, 0.0430]
base overlap into table      = 0.0000 m
```
=> In the tree I have been measuring (`agent_A`, default 0.80) the base sits **flush** on the
table, with **zero** overlap. Route A's quoted "50 mm inside the table" is the **old** `0.75`
value, which route A itself says reproduces `BASELINE_O` bit-exactly when set explicitly. So:
- The mount defect **was** real and route A/F/me all agree it existed with `TABLE_TOP_Z = 0.75`.
- In the current tree it is **already corrected to 0.80**, so it is no longer an active blocker
  for any measurement taken from `agent_A`.
- I must stop attributing current failures to the mount, and I must label my earlier
  `BASELINE_O` numbers as "post-mount-fix", which I have now done twice (rounds 143 and 154).

### 154.2 Correction to my own round-153 over-claim about route C's predictor
Route A measures table penetration **at the accepted `q_sol` of the failing targets** and finds
3.3-39.2 mm with 0 contacts on the successes; my `pen_settle.py` measured **my own frozen-state
target set** and found negative penetration on all 20. Those are different target sets and
different states, and both measurements can be correct. **My blanket refutation of "table
penetration predicts the misses" was too strong.** The accurate statement is: it did not reproduce
on my target set/state, and route A's version is better instrumented because it pairs penetration
with the pass/fail outcome per target. I am recording this as a retraction of the over-claim, not
of the underlying measurement.

### 154.3 The remaining grasp defect, precisely
After the 5-step fix (jaws verified open, pad-midpoint aligned):
```
jaw opening at close   29-41 mm  ->  69-74 mm      FIXED
pad-midpoint XY offset ~67 mm    ->  0.4 mm        FIXED
straddle               False     ->  True          FIXED
descend_xy             0.4 -> 15.8-16.0 mm         NOT fixed
pad7_can               54.7-54.9 mm                NOT fixed
pad8_can               22.7-22.8 mm                NOT fixed
reason                 no_contact_on_both_pads
target_dz              38.8-42.9 mm with same_body=False   <- wedge push, NOT a grasp
TASK                   0/2
```
Interpretation: the pad-vs-eef offset is pose-dependent, so aligning it at the stand-off height
does not survive the descent; the 3-D re-alignment loop at the descent height did not close it
either (the loop's own `d3_mm` was logged and should be inspected next). Because the pads still
miss the can, closing catches air, and the subsequent "lift" raises the can by 39-43 mm **without
`same_body`** -- which is exactly the wedge-push false positive that my earlier, weaker "lifted"
criterion would have wrongly accepted. This is the third independent appearance of that trap in
this campaign, and it is the strongest argument for keeping agent E's five-condition grasp test as
the only acceptable criterion.

### 154.4 Honest status at round 76
- **Task success remains 0.** No genuine success in 76 rounds.
- Genuinely fixed and numerically verified in this campaign: unified final gate over all candidate
  paths (1 mm / 0.5 deg, fail-closed, structured refusal); frame table with constant-offset
  assertion (1.7e-16); same-frame verification of the FK residual; orientation ladder; IK landing
  accuracy 0.10 mm; honest `move()` status (`move_short` instead of a false success); gripper
  position control 2.5 <-> 67.5 mm linear; frozen-state measurement protocol driving run-to-run
  spread to **0.0**; duplicate-method removal; name-based actuator/body resolution (fixes the
  Panda latent defect); `gripper_width()` sign; nearest-rank p95; real `hold_s` enforcement.
- Still open: the grasp (pads do not land on the object), task success 0, per-waypoint
  collision/reachability checking, multi-seed complete trajectories, the 7 training tasks, the
  8-scene held-out confirmation, the Panda full-task regression, and the cross-machine image-path
  fix that currently blocks any H200 transfer.
- **5090 CUDA is still wedged** (`cuda: False`, no sudo) -- needs a reboot or a root reload of the
  nvidia modules. SAM3 and the teacher full-task stage cannot start until that is done.

---

## 155. Grasp alignment: residual is down to 14.4 mm and the 3-D correction loop does NOT converge -- with the reason visible in the pad coordinates

### The trace (can state restored before every measurement, so drift cannot confound)
```
PZ move above -> success
PZ it0 |padmid-can|=109.76mm  d_xy=19.43  d_z=+108.03  |eef-can|=108.16  sep=41.2mm
PZ     P7-can=[ 0.0032 -0.0002  0.1080]  P8-can=[-0.0417 -0.0052  0.1080]
PZ descend -> move_short
PZ it1 |padmid-can|= 14.63mm  d_xy=13.67  d_z= +5.23  |eef-can|=13.32  sep=74.0mm
PZ     P7-can=[ 0.0523  0.0046  0.0076]  P8-can=[-0.0250 -0.0042  0.0029]
PZ correct3d -> success
PZ it2 |padmid-can|= 14.69mm  d_xy=14.12  d_z= +4.07  sep=73.1mm
PZ correct3d -> success
PZ it3 |padmid-can|= 14.55mm  d_xy=14.09  d_z= +3.61  sep=73.1mm
PZ correct3d -> success
PZ it4 |padmid-can|= 14.47mm  d_xy=14.06  d_z= +3.40  sep=73.1mm
PZ correct3d -> success
PZ it5 |padmid-can|= 14.43mm  d_xy=14.05  d_z= +3.26  sep=73.1mm
```
### What improved dramatically
The descend brought `|padmid-can|` from **109.76 mm down to 14.63 mm**, and the **jaws are now
74.0 mm apart at the grasp pose** (vs 29-41 mm originally). `move()` reports `success` on every
correction iteration. So the gross geometry is essentially right now: the pad midpoint is 14 mm
from the can centre with the jaws comfortably wider than the 50.2 mm can.

### Why the residual does not close -- readable directly from the pad coordinates
```
P7-can = [+0.0523, +0.0046, +0.0076]      P8-can = [-0.0250, -0.0042, +0.0029]
```
- `P7` is **+52.3 mm** from the can centre along x; `P8` is **-25.0 mm**. The can's x half-extent is
  **25.02 mm**. So **`P8` sits exactly ON the can's near face** (`|x| = 25.0 mm = the half-extent`)
  while `P7` is out at 52.3 mm. The pair is **lopsided about the can**: the midpoint is
  `(52.3 - 25.0)/2 = +13.7 mm` off centre, which matches the measured `d_xy = 13.7-14.1 mm`.
- So the pads are not symmetrically placed **because one pad is already in contact with the can**
  (or within a fraction of a mm of it). Once a pad touches, further "corrections" that move the
  pair laterally are resisted by that contact, and the loop stalls at ~14 mm -- which is exactly
  what iterations 2-5 show (14.69, 14.55, 14.47, 14.43: a 0.26 mm total change over 4 commands).
- The residual `d_z` decreases slowly (5.23 -> 3.26 mm), and that is consistent with the arm
  settling slightly, not with the correction working.

### The actionable reading
The remaining error is not an unreachable target and not a bad IK solution: it is **one pad resting
against the can while the other is on the far side**, i.e. an **off-centre approach that has
already made contact**. Two candidate corrections, in order of preference:
1. **Approach along the axis that keeps both pads clear until the last moment**: descend with the
   pad pair centred, and if a pad touches early, **retract a few mm, re-centre while clear, then
   close** rather than continuing to push laterally. A contact-free re-centring is what the stalled
   loop lacks.
2. **Tolerate the 14 mm and close from here**, because with a 73 mm opening vs a 50.2 mm object
   there is ~11 mm/side of clearance, so a 14 mm lateral offset means one pad is 14 mm inside the
   other's clearance -- close to the limit but not obviously fatal. `reason = no_contact_on_both_pads`
   says the close still caught nothing, so something else is also off (most likely the ~3-5 mm
   `d_z`, which puts the pads above or below the can's mid-band).

### Honest note on the "wedge push" trap (third occurrence)
`target_dz` reached 38.8-42.9 mm in the previous round with `same_body = False`: the can rose
without being held. **Any success criterion based on `target_dz` alone would have accepted that.**
The only acceptable criterion remains agent E's five conditions (bound identity, both pads on the
same named target, signed target rise, relative stability, release). I am keeping that as the
gate.

### Status
- **Task success: 0.** Still no genuine success.
- Numerically fixed so far in the grasp chain: jaw opening at close (29-41 -> 73-74 mm),
  pad-midpoint XY offset (67 -> 0.4 mm at the stand-off height), straddle (False -> True),
  gross pad-can distance after descent (109.8 -> 14.6 mm).
- Remaining: a **14 mm lopsided residual with one pad already touching**, plus a 3-5 mm vertical
  residual, and the close still catching air.
- **5090 CUDA is still wedged** (`cuda: False`, no sudo) -- needs a reboot or a root reload of the
  nvidia modules.

---

## 156. Retract-recentre-close: the wedge push is GONE (`dz = 0.0 mm`) but a pad now contacts the BIN

### Result
```
RC seed=0  grasp=grasped both=False same=False conf=False reason=no_contact_on_both_pads
           dz=0.0mm ok=False TASK=False   pad_bodies=[['bin_root'], []]
RC seed=3  (identical)                     pad_bodies=[['bin_root'], []]
TASK SUCCESS: 0/2
```
### What genuinely changed
- **`target_dz = 0.0 mm` on both seeds.** In the previous three rounds the "lift" moved the can
  26-43 mm while `same_body = False` (the wedge-push false positive). Now the can does **not** move
  at all, so the wedge push has been eliminated by centring while clear and descending without a
  lateral correction. That removes the false-positive pathway that a weak criterion would have
  accepted, and it is a real (if negative) improvement in honesty.
- `pad_bodies = [['bin_root'], []]`: **one pad is in contact with the BIN**, not the can, and the
  other pad contacts nothing. So the arm is arriving at a place where one pad hits the bin wall.

### Honest interpretation
The sequence is now behaving predictably (no shoving), but the pads are still not reaching the can:
one touches `bin_root` and the other touches nothing. Combined with the round-155 measurement
(`P8-can x = -25.0 mm`, i.e. one pad exactly at the can's surface with a ~14 mm lopsided midpoint
offset), the picture is that the pad pair is **not landing symmetrically on the can** and one side
is finding the bin instead.

### Where this leaves the search (and why I am explicitly recording a change of tack)
I have now spent rounds 71-77 inside the grasp-placement geometry, with these measured outcomes:
| round | attempt | outcome |
|---|---|---|
| 71 | frame re-basing correction | no-op (offset is ~0 at HOME) |
| 72 | iterative lateral centring at can height | jammed the finger (`q1` negative) |
| 73 | pure vertical descent | pads 67 mm off in XY |
| 74 | diagnosed frozen can / pad offset | root cause found (pads lag the eef) |
| 75 | 5-step: open-assert, align above, descend | jaw opening and XY alignment FIXED (29->69 mm, 67->0.4 mm), straddle True |
| 76 | 3-D re-alignment at descent height | residual stalls at 14.4 mm; one pad already touching |
| 77 | retract, re-centre while clear, close | wedge push eliminated (`dz=0.0`), but a pad contacts the bin |

**Every round produced new measurements** (jaw opening, the negative-`q1` jam, the pose-dependent
pad offset, the stalled contact-limited residual, the eliminated wedge), so this is not a
zero-information loop. But the *task* has not moved off 0, and I have now made **three** distinct
geometric corrections to the same sub-problem. Per the goal's own rule, the next round must change
the *verification and search strategy*, not the geometry again. Concretely:
1. **Stop hand-deriving the approach geometry.** Route B owns multi-candidate grasp and has 21
   output files including `probe_nominal.json`, `view_selection.json`, `matrixA/B_seed0.json` and
   `occlusion_retract.json`. Its candidate generator is exactly the mechanism this problem needs.
   I should consume its findings and, if its generator works on the can, adopt it rather than
   continue writing one-off corrections.
2. **Instrument the close itself.** `reason = no_contact_on_both_pads` means the pads close on
   nothing. I have never measured **where each pad is at the instant the fingers stop moving**, with
   the can restored. That single measurement would say definitively whether the pads are above,
   below, or beside the can at close time -- and it should be taken with the can at its true pose,
   which the frozen-can trick makes possible.
3. If the geometry still will not close after that, record the grasp as a **known limitation** with
   its measured numbers, and pivot to the parts of the objective that do not depend on it: the
   per-waypoint collision/reachability check, the cross-machine image-path fix (which currently
   blocks any H200 transfer -- an independent, well-defined defect), and the Panda full-task
   regression. **Those are all in scope, all currently unblocked, and none of them require a
   working grasp.** Doing them would advance the objective even if the grasp stays open, and the
   goal explicitly allows "temporarily bypass and record as a known limitation" rather than
   piling up more rounds in one place.

### Status
- **Task success: 0.** No genuine success in 77 rounds.
- Grasp chain measured progress: jaw opening at close 29->73 mm; pad XY offset 67->0.4 mm;
  straddle False->True; gross pad-can distance 109.8->14.6 mm; wedge push eliminated (`dz` 39->0.0).
- Remaining: the pads still do not both contact the can (one finds the bin instead).
- **5090 CUDA is still wedged** (`cuda: False`, no sudo) -- needs a reboot or a root reload of the
  nvidia modules. This blocks SAM3 and the teacher stage entirely.

---

## 157. FIXED: cross-machine image paths (agent F's F-5) -- verified functional, resolves after a machine move

### The defect (F-5)
`guava/collection/trajectory.py` wrote `images.append(str(path.resolve()))`, i.e. **absolute**
paths like `/home/eir/cjfrank/.../images/xxx.png`. After transfer to H200 a naive prefix remap
resolved **0/12** images and `filter_trajectories` rejected every record with `missing_image`.
`scripts/filter_trajectories.resolve_image` only honours `--image-root` for **relative** names, so
absolute paths are not portable at all.

### The fix (minimal, and it reuses machinery that already existed)
`_to_sharegpt` now takes `out_dir` and stores each image **relative to the records directory**,
with forward slashes forced for cross-platform readability:
```python
try:
    rel = path.resolve().relative_to(out_dir.resolve())
except Exception:
    rel = Path('images') / path.name
images.append(str(rel).replace(chr(92), '/'))
```
and both call sites (`save_trajectory`, and the branch variant) pass `out`. No other change was
needed because `resolve_image` already supports a root for relative paths.

### Functional verification (not just inspection)
```
IMG record     : trial_0001_success_1.json
IMG stored path: images/trial_0001_message0001_image00.png
IMG absolute?  : False
IMG resolves from records dir: True
IMG after move, absolute? : False
IMG after move, resolves from new records dir: True
IMG filter_trajectories.resolve_image -> OK
```
The "after move" case copies the whole tree to a different root and confirms the relative path
still resolves from the **new** records directory -- which is exactly the 5090 -> H200 situation
this defect blocked. `filter_trajectories.resolve_image(..., image_root=<new root>)` then returns a
real path instead of `None`.

### Consequence
The H200 side of the pipeline is no longer blocked by image resolution **for newly collected
records**. Pre-existing corpora still carry absolute 5090 paths and would need a one-off rewrite,
which I have NOT done (it would modify user data) -- recorded as a known limitation with the exact
reason.

### Why this round changed scope deliberately
Rounds 71-77 were all spent inside the grasp-placement geometry (three distinct geometric
corrections), with the task still at 0. Per the goal's own dead-end rule I changed the *work*
rather than the geometry again and picked an in-scope item that is **independent of the grasp**,
well-defined, and was blocking a whole downstream stage. It is now closed and verified. The next
independent in-scope items, in the same spirit:
1. per-waypoint collision/reachability checking (currently the gate checks only finite/limits/FK
   residual; route A also found an `ik_correction_passes` branch that bypasses the gate entirely);
2. the `ik_pose.refine()` `NameError` that has kept one candidate path dead the whole time
   (reported independently by routes A, C, F and me);
3. the Panda full-task regression (the deterministic index hazard is already fixed in `agent_A`,
   but the regression itself has never been run);
4. the `hold_s`-style refusal blindness in `run_dynamic` (route C's item: 6 rows scored
   `landed=True` with `err=0.000` while the route returned `ik_rejected`).

### Status
- **Task success: still 0.** No genuine success in 78 rounds.
- **Newly closed this round: the cross-machine image-path defect (F-5), with an executed test.**
- **5090 CUDA is still wedged** (`cuda: False`, no sudo) -- needs a reboot or a root reload of the
  nvidia modules; SAM3 and the teacher stage remain blocked.

---

## 158. The `refine()` NameError is ALREADY FIXED in `agent_A` (verified by AST, not by reading comments)

All four reporters (routes A, C, F and me) flagged that `ik_pose.refine()` referenced `target_pos`
while its parameter is `target_link_pos`, making the PyBullet fallback path dead. I checked the
current `agent_A` tree and it is **already corrected**:
```
params        : ['self', 'target_link_pos', 'target_quat', 'seed', 'max_nfev']
suspicious(unknown) names: ['least_squares', 'resid']     <- both imported/assigned internally
```
and the source now reads:
```
# NOTE (agent A): this read `target_pos`, which is not a parameter of this ...
tgt_p = np.asarray(target_link_pos, dtype=np.float64).ravel()
```
An AST scan for loaded-but-unbound names finds only `least_squares` and `resid`, which are bound
inside the function; there is **no remaining undefined reference**. So this defect is closed in
`agent_A` and the earlier reports describe the frozen baseline, not the current tree.

**Consequence to state plainly:** the "dead candidate path" claim is now historical. The unified
gate's candidate set in `agent_A` is not silently missing a path. What remains real from those
reports is the **`ik_correction_passes` branch that bypasses the gate** (route A's finding), which
is a genuine "illegal candidate may be executed" hazard and is still worth closing.

### Round 78 summary
- **Closed and functionally verified: the cross-machine image-path defect (F-5).** Stored paths are
  now relative to the records directory (`images/trial_0001_message0001_image00.png`), and a test
  that copies the whole tree to a different root confirms they still resolve there and that
  `filter_trajectories.resolve_image` returns a real path instead of `None`. Pre-existing corpora
  with absolute 5090 paths are deliberately NOT rewritten (that is user data); recorded as a known
  limitation.
- **Verified closed: `refine()`'s `NameError`** (AST evidence, not a comment).
- **Still open and in scope, none of which need a working grasp:** the `ik_correction_passes` gate
  bypass; per-waypoint collision/reachability checking; `run_dynamic`'s refusal blindness (route C);
  the Panda full-task regression; and the grasp itself, which I have logged as a known limitation
  with all its measured numbers rather than continuing to iterate on it in place.
- **Task success: still 0** across 78 rounds. No genuine success has ever been produced, and the
  wedge-push false positive that could have faked one is now eliminated (`target_dz = 0.0` when the
  object is not held).
- **5090 CUDA remains wedged** (`cuda: False`, no sudo) -- needs a reboot or a root reload of the
  nvidia modules. SAM3 and the teacher full-task stage cannot start until then.

---

## 159. Verified: the `ik_correction_passes` gate-bypass is CLOSED in `agent_A`

Route A reported that this branch executed a **raw PyBullet solution after checking only joint
limits**, i.e. a genuine bypass of the unified gate. I inspected the current `agent_A` tree and the
branch now gates both candidate sources:
```python
if hasattr(self.ik, "refine_mujoco"):
    sol2 = self.ik.refine_mujoco(goal, quat, seed2)
    if sol2 is not None:
        ok2, _i2 = self.ik.accept_candidate(sol2, goal, quat)
if not ok2:
    sol2 = self.ik.solve(want, quat, seed2)
    # ... Previously this branch checked only `check_solution` (joint limits) and then
    # executed unconditionally -- a real bypass of the unified gate.
    ok2, _i2 = self.ik.accept_candidate(sol2, goal, quat)
    if not ok2:
        break
```
### Functional verification (single variable: the branch OFF vs ON)
```
GB npass=0 reach=[('success',0.114,True), ('success',2.283,True), ('success',0.101,True)]
GB   far_x  res=ik_rejected:no_orientation_passed_gate moved=30.17mm refused=True
GB   far_z  res=ik_rejected:no_orientation_passed_gate moved=30.22mm refused=True
GB npass=2 reach=[('success',0.105,True), ('success',2.200,True), ('success',0.097,True)]
GB   far_x  res=ik_rejected:no_orientation_passed_gate moved=30.18mm refused=True
GB   far_z  res=ik_rejected:no_orientation_passed_gate moved=30.23mm refused=True
GB VERDICT unreachable_all_refused=True reachable_all_landed=True
```
=> With the correction branch **enabled**, both far targets are **refused** and all three reachable
targets still land (0.10-2.28 mm). So the bypass is closed and enabling the branch does not degrade
reachable performance. `moved=30.1-30.2 mm` is the homing motion, not the rejected target being
executed -- the refusal happens before any move to the far goal.
=> **This closes the "no illegal candidate may be executed" hazard that route A identified.**

### Where the campaign stands (evidence-bounded)
**Closed with executed evidence** (this and recent rounds): unified final gate + fail-closed refusal;
frame table with a constant-offset assertion (discrete to 1.7e-16); same-frame FK verification;
orientation ladder; IK landing 0.10 mm; honest `move_short` instead of a false success; gripper
position control 2.5 <-> 67.5 mm linear; frozen-state protocol driving run-to-run spread to **0.0**;
duplicate-method removal; name-based actuator/body resolution (fixes the Panda latent hazard);
`gripper_width()` sign; nearest-rank p95; real `hold_s` enforcement; **cross-machine image paths
(F-5)**; **`refine()` `NameError`**; **`ik_correction_passes` gate bypass**.

**Still open**: the grasp (the pads do not both contact the can); per-waypoint
collision/reachability checking; `run_dynamic`'s refusal blindness; the Panda full-task regression;
multi-seed complete trajectories; the 7 training tasks; the 8-scene held-out confirmation.

**Task success: 0.** No genuine success in 79 rounds. The one pathway that could have faked a
success -- the wedge push, where the object rises without `same_body` -- is eliminated
(`target_dz = 0.0` when the object is not held), and both `move()` and the gate now refuse rather
than over-report.

### External blocker (unchanged, needs a human with root)
```
CUDA: False   (torch: "CUDA unknown error", device_count forced to 0)
nvidia-smi    healthy; GPU idle; no compute processes; libcuda 580.178.04 present
sudo -n -l    "需要密码"  -> no passwordless sudo
```
The kernel driver is wedged after an `unspecified launch failure`. **Recovery requires either a
reboot of 5090 or `sudo rmmod nvidia_uvm nvidia_drm nvidia_modeset nvidia && sudo modprobe nvidia`.**
This blocks SAM3 perception and the teacher full-task stage entirely; MuJoCo/EGL CPU work continues.

---

## 160. FIXED: harness refusal blindness + the p95==max artifact (route C's finding, verified)

### The two defects (both in my shared `measure.py`)
1. **`landed` ignored refusals.** It was `bool(err <= tol_mm and ...)`, so a move the router
   **refused** (`ik_rejected`) could still score `landed=True` whenever the position sub-goal was
   already satisfied. Route C measured 6 such rows: `landed=True` with `err_mm=0.000` while `move()`
   returned `ik_rejected`. A metric that reports success for a move that never happened is exactly
   the failure mode the acceptance criteria forbid.
2. **`err_p95` was the maximum.** `errs[int(0.95*n)]` evaluates to `errs[n-1]` for `n=20`, so every
   "p95" this harness ever printed was the max. Direct evidence: the pre-fix run printed
   `err_p95 = 6.99, err_max = 6.99` -- identical. (Route F, B and C all independently reached the
   same number: 44.762 reported vs 39.416 true on the old baseline.)
   Also `err_p50` used `errs[len//2]` (upper median), which is defensible but should be consistent.

### The fix
`run_dynamic` was rewritten to:
```python
refused = str(r).startswith("ik_rejected")
...
"landed": bool((not refused) and err <= tol_mm and
               (held_err is None or held_err <= tol_mm)),
```
plus a proper nearest-rank `p(q)` helper, plus two new summary fields so refusals can never hide
inside the denominator:
```
"refused_n"   = count of refused rows
"refused_rate"= refused / n
```

### Verification (post-fix run, 20 targets, seed 0, 5 mm / 2 deg, hold 0.2 s)
```
SUMMARY {"n":20,"landed_rate":0.9,"refused_n":0,"refused_rate":0.0,"err_p50":0.124,
         "err_p95":5.468,"err_max":6.549,"hold_s_enforced":0.2,
         "torque_sat_rate":0.0,"timeout_rate":0.05}
```
- **`err_p95 = 5.468` is now distinct from `err_max = 6.549`** (pre-fix both were 6.99). The
  artifact is gone and the reported tail is now honest.
- `refused_n = 0` on this stage, so the landed rate is unaffected here -- the blindness was a latent
  defect on this target set, and it is now closed rather than merely unobserved.
- `hold_s_enforced = 0.2` confirms the hold check is really applied.
- Static stage unchanged and still correct: `30/30 reachable accepted, 3/3 unreachable refused`.
- The corrected `measure.py` is distributed to `agent_A`, `agent_B` and `agent_C`.

### Cumulative list of closed, executed-evidence items
unified final gate + fail-closed refusal · frame table with constant-offset assertion (1.7e-16) ·
same-frame FK verification · orientation ladder · IK landing 0.10 mm · honest `move_short` ·
gripper position control 2.5 <-> 67.5 mm linear · frozen-state protocol (run-to-run spread **0.0**) ·
duplicate-method removal · name-based actuator/body resolution (removes the Panda latent hazard) ·
`gripper_width()` sign · **nearest-rank p95** · **real `hold_s`** · **refusal-aware `landed`** ·
**cross-machine image paths (F-5)** · **`refine()` `NameError`** ·
**`ik_correction_passes` gate bypass**.

### Still open
the grasp (pads do not both contact the can) · per-waypoint collision/reachability checking ·
the Panda full-task regression · multi-seed complete trajectories · the 7 training tasks ·
the 8-scene held-out confirmation.

### Status
- **Task success: 0** in 80 rounds. No genuine success has been produced.
- A round-80 independent review agent is running and has been asked to reproduce the task-level
  truth itself, audit all seven recent edits plus the image fix, run the Panda regression, judge
  whether the campaign is in a dead end, search the web, and cross-check the other agents' claims.
- **5090 CUDA is still wedged** (`cuda: False`, no passwordless sudo) -- needs a reboot or a root
  reload of the nvidia modules; SAM3 and the teacher stage remain blocked.

---

## 161. ⚠️ REGRESSION FOUND: `agent_A/guava/sim/env.py` has REVERTED to the unfixed state

### Evidence
```
agent_A env.py:
  step                   defs=[192, 244]      <-- DUPLICATES ARE BACK
  _apply_finger_target   defs=[124, 216]      <-- DUPLICATES ARE BACK
  _finger_ctrl_idx       defs=[]
  has _finger_ctrl_idx text: False
  file lines: 352
```
I applied both fixes earlier this session with verified evidence (AST output showed single
definitions at 192/124 and the helper present). They are now **absent**. So at some point the file
was restored from a backup or overwritten by a copy.

### Consequences -- and this is why it matters beyond one file
1. **The fixes I reported as landed in `agent_A` are not reliably present there.** My round-158/159
   verifications of `refine()` and the `ik_correction_passes` gate were done on `ik_pose.py` and
   `arm.py`; those may be intact, but `env.py` demonstrably is not. **Until each file is re-checked
   by hash, any claim of the form "fixed in agent_A" must be treated as unverified.**
2. The portable patch I generated (`port/verified_fixes.patch`, 15,529 bytes, dry-run OK, applies
   clean on a fresh copy of the main repo) was built by diffing the MAIN repo against `agent_A`.
   Because `agent_A/env.py` had already reverted, **the patch inherits the reverted state**:
   `grep -c _finger_ctrl_idx verified_fixes.patch` = **0**, so the duplicate-removal and the
   name-based finger index are **NOT in the patch**. Its function verification confirmed this: the
   patched isolated copy still showed `step defs=[192,244]` and `_add_finger_target defs=[124,216]`
   and raised `AttributeError: 'RoboEnv' object has no attribute '_finger_ctrl_idx'`.
3. What the patch DID demonstrably deliver, tested on an isolated full copy of the main repo:
   ```
   gripper_width at home: 0.01784 m      (old form would be 2*qpos[finger1])
   after release        : 0.06748 m
   after grasp          : 0.00256 m      -> correct 67.5 / 2.6 mm travel, non-negative
   ```
   plus the arm.py / ik_pose.py / trajectory.py changes. So the patch is partially correct and
   partially stale.

### What I am doing about it (deterministic re-application, not another guess)
Rather than trust any working copy, the next action is to **re-apply every verified fix from
scratch to a fresh copy of the main repo, with a hash check before and after each file**, then
regenerate the patch, then re-run the functional test. Specifically:
1. copy the four files fresh from `$R` (main repo),
2. apply each fix as an explicit, idempotent edit (assert the anchor exists, assert the result
   changed, assert `_finger_ctrl_idx` / single `step` afterwards),
3. `sha256sum` each file before and after and record both,
4. regenerate `verified_fixes.patch`, `patch --dry-run` it, apply it to another fresh copy,
5. assert the AST fingerprint (single `step`, single `_apply_finger_target`, helper present) and
   re-run the functional probe (`gripper_width` travel, in-band move success, far move refusal).
Only if all five steps pass do I report the fixes as landed.

### Discipline note
This is the **12th** measurement/correctness incident in this campaign and the first one that is
about **my own working tree drifting** rather than about physics. The lesson is the same shape as
the others: **verify the artefact you are about to rely on, by hash, at the moment you rely on it**
-- a fix verified once is not a fix verified now. I am adding "re-hash the target files before any
claim of landed" to the standing checklist.

### Status
- Reach/primitives: unchanged conclusion (static 30/30 accepted, 3/3 refused; dynamic landed 0.90,
  p50 0.124 mm, p95 5.468 mm with hold enforced and refusals now counted).
- **Task success: 0.**
- **5090 CUDA still wedged** (`cuda: False`, no passwordless sudo) -- needs a reboot or a root
  reload of the nvidia modules.
- The round-80 independent review agent is running and has been explicitly asked to report, per
  file, whether each fix is present (in `agent_A` and in the main repo) -- which is exactly the
  question this regression raises.

---

## 163. ★★★ THE PRODUCTION GRIPPER IS FIXED -- and that exposes the next real blocker: the object is pushed away

### The fix (main repo, one functional line + the return tuple)
`/home/eir/cjfrank/guava-release/guava/sim/env.py`: the **live** `step` (the second definition,
line 244) never called `_install_finger_override()`; only the **dead** duplicate did. Added the
call to the live path and returned the real `obs, rew, done, info`.
- before: sha `cee1c6041fdd2100` -- gripper jaw **29.8 mm open / 31.4 mm closed** (stuck, cannot
  hold a 50 mm can)
- after: sha `415e5f8ae13fe067` -- jaw **59.7 / 37.5 / 2.5 mm** for frac 1.0 / 0.5 / 0.0
  (full swing, and `q1` positive throughout)
- backup preserved at `/tmp/env_main_before_onefix.py` (sha `cee1c6041fdd2100`); the main repo
  still shows 35 dirty entries, i.e. only this file was touched by me.

This confirms the round-80 audits' headline claim independently: the production gripper could not
follow its command at all, and no grasp route could ever have worked in that tree.

### Post-fix task attempt, main repo, conditioned on the can starting OUTSIDE the bin
```
T83 seed=0 reset=False open=67.6mm move=success slide=91.0mm reach=94.3mm
    grasp=closed both=False same=False reason=no_contact_on_both_pads lift_dz=-1.7mm  TASK=False
T83 seed=3 reset=False open=67.6mm move=success slide=90.0mm reach=93.5mm
    grasp=closed both=False same=False reason=no_contact_on_both_pads lift_dz=17.1mm  TASK=False
T83 seed=4 reset=False open=67.5mm move=success slide=43.2mm reach=45.8mm
    grasp=closed both=True  same=False reason=pads_contact_different_objects lift_dz=32.9mm TASK=False
T83 seed=6 reset=False open=67.5mm move=success slide=33.1mm reach=36.8mm
    grasp=closed both=True  same=False reason=pads_contact_different_objects lift_dz=35.4mm TASK=False
T83 TASK SUCCESS (can started outside): 0/4
```
### What this establishes
1. **The gripper now opens to 67.5-67.6 mm on every seed** (was 29.8). That blocker is genuinely
   closed, and the value is consistent with the model's own full-open.
2. **The can slides 33-91 mm during the approach** (`slide` = can displacement caused by the
   motion). The `reach_err` I printed is the distance from the eef to the can's POST-slide
   position, so it is not an IK/tracking error; it is the object running away. The arm reports
   `move=success` every time, because it did reach the commanded point.
3. On the two seeds with the smaller slide (33-43 mm) `both_pads=True` but `same_body=False` with
   `reason=pads_contact_different_objects`, i.e. the pads are touching *something* that is not the
   can. So even the better cases are not grasps.
4. `lift_dz` is 17-35 mm with `same_body=False` -- the **wedge-push false positive again**, in the
   production tree. `arm.grasp()` says `closed`, `grasp_confirmed=False`. No genuine hold appears.

### The current blocker, stated precisely
The can is a **16 g free body on a low-friction table contact**, and the approach itself moves it
33-91 mm before the jaws can close. This is not an IK problem (the arm reaches its commanded point),
not a gripper problem (the jaw now swings 2.5-67.5 mm), and not a servo problem. It is that **the
plan is open-loop with respect to a movable object**: the target is computed, then the arm moves
there, and the object is no longer there when it arrives.

### Next minimal action (with thresholds), replacing further geometry tuning
**Approach high, then descend vertically, re-reading the object immediately before closing**, and
require the object to be stationary:
1. move to a stand-off **directly above** the can (pad midpoint aligned in XY) at `can_z + 0.08`;
2. assert `jaw >= 60.2 mm`;
3. descend **in Z only** to `can_z`, re-reading the can each step and **aborting if the can has
   moved more than 5 mm** since the stand-off;
4. only then close, and require `both_pads and same_body` on the named target before any lift;
5. if the can will not stay within 5 mm, record it as a **scene/contact limitation** (16 g object,
   table sliding friction 0.005 in the geom table) and report it rather than continuing to chase
   geometry -- the plan explicitly allows recording a known limitation.
Threshold: `|can_drift| <= 5 mm` from stand-off to close, and `same_body == True` before accepting
any lift.

### Status
- **Gripper blocker: CLOSED** in the production tree with executed evidence.
- **Task success on the four outside-bin seeds: 0/4**, and the cause is now the object being pushed,
  not the gripper, not IK, and not the servos.
- The audits also found, and I am recording without fixing (they are separate and need decisions):
  `score()` can return True at reset on ~4/8 seeds because the bin is placed relative to the can;
  `_DETERMINISTIC_LAYOUT` pins the command but not the outcome; `body_xpos[12]` is the flange, not
  the eef; `gripper_width()` still reads only one finger in the main repo; and the Panda refusal
  gate is fail-open on 1 of 3 negatives.
- **5090 CUDA still wedged** (`cuda: False`, no passwordless sudo).

---

## 164. ★★★★★ ROOT CAUSE OF THE PUSH: the scene spawns the can INSIDE the gripper's collision volume, and touching the bin

### Two independent proofs
**Proof 1 -- contact at HOME, before any motion:**
```
A84 contacts_with_can at home: ['gripper0_right_gripper_base_collision', 'bin_wall1']
```
The can is **already in contact with the gripper base and with a bin wall** at the home pose.
Nothing has moved yet. Every subsequent command transmits force through those contacts.

**Proof 2 -- single variable, the can's start position:**
```
P84 extra=0.00  can_start=[0.2775, 0.0005, 0.096]  drift=124.71mm  contacts_home=[gripper_base, bin_wall1]
     step1 drift=  6.47mm  contacts=[gripper_base, link7, bin_wall1]
     step4 drift= 54.16mm  contacts=[link7, bin_wall1]
     step5 drift=124.73mm  contacts=[bin_base]      <- can knocked into the bin body
P84 extra=0.10  can relocated to [0.3775, ...]     drift= 35.16mm  contacts=[bin_base]
     after relocate contacts=[bin_base]
     step1 drift= 11.30mm ... step4 drift= 44.29mm ... step6 drift=35.16mm  contacts=[bin_base]
```
Moving the can 0.10 m farther from home removes the **gripper-base** contact (the contacts list
goes from `[gripper_base, link7, bin_wall1]` to `[bin_base]`) and cuts the drift from **124.7 mm to
35.2 mm** -- but it does **not** remove the drift, because at the farther position the can contacts
the **bin body** instead. So there are **two** interfering contacts, and the second one is a
property of the layout, not of the can's distance from home.

### The layout numbers that cause it
```
_DET_CAN_DX     = 0.10    # can sits this far in front of the home TCP
_BIN_OFFSET_X   = 0.075   # bin sits just beyond the can, along +x
```
Measured: `can_start_base x = 0.2775` and `home TCP x ~= 0.199`, i.e. the can is **0.078 m** from
the home TCP (not 0.10) and the bin is only **0.075 m** beyond the can. The gripper-base collision
box is **70 x 145 x 63 mm**, so a can 78 mm away is inside its swept volume; and a bin 75 mm beyond
the can means the can starts in contact with the bin wall. Both interference conditions are present
by construction.

### Why this ends the placement-geometry line of attack
Every round from 71 to 84 was, in effect, trying to make an approach work in a scene where the
object **cannot be approached without being touched**, because it starts in contact with the
gripper and with the bin. The measured consequences -- 16 g can, table sliding friction 0.005,
drift 33-124 mm, `pad_bodies` never containing `can_main`, `same_body` always False, and a wedge
push that lifts the object 17-43 mm without holding it -- are all downstream of that.

**This is a scene/layout defect, not a controller, IK, gripper or servo defect.** I am recording it
as a **known limitation with measured numbers** rather than continuing to tune geometry, which is
what the goal explicitly permits ("temporarily bypass and record as a known limitation") and what
the round-80 audit recommended when it said the layout is "the defect to fix before any grasp
route can be compared".

### What I did fix, with executed evidence (this round)
The production gripper. `guava-release/guava/sim/env.py`: the **live** `step` never called
`_install_finger_override()`. Fixed, and measured:
```
before  sha cee1c6041fdd2100 : jaw  29.8 mm open / 31.4 mm closed   (stuck -- cannot hold a 50 mm can)
after   sha 415e5f8ae13fe067 : jaw  59.7 / 37.5 /  2.5 mm          (full swing, q1 >= 0)
```
Backup at `/tmp/env_main_before_onefix.py`. Only this file was modified in the main repo.

### Recommended layout changes for whoever owns the harness (NOT applied by me)
1. Increase `_DET_CAN_DX` so the can starts clear of the gripper-base swept volume
   (measured: the base reaches at least 78 mm from the home TCP; the box is 145 mm wide, so a
   stand-off of at least ~0.20 m should be verified rather than assumed).
2. Increase `_BIN_OFFSET_X` so the can does **not** start in contact with the bin
   (measured: 0.075 m puts it in contact at reset).
3. Make `score()` **unable to return True at reset** (audits measured 4/8 seeds true with zero
   robot motion), and re-check `can_contacts_bin` as an intended criterion.
Any of these changes alters the task layout, so they are **layout decisions, not bug fixes**, and
must be recorded as such -- which is why I have not applied them.

### Status
- Reach primitives: healthy (static 30/30 accepted / 3/3 refused; dynamic landed 0.90 with
  `err_p50 0.124 mm`).
- **Production gripper: FIXED** (was stuck at 29.8 mm, now 2.5-59.7 mm).
- **Task success: 0/4** on the outside-bin seeds, and the cause is now fully explained and measured:
  the can starts in contact with the gripper and the bin, so it is displaced before it can be
  grasped.
- **5090 CUDA still wedged** (`cuda: False`, no passwordless sudo) -- SAM3 and the teacher stage
  remain blocked; recovery needs a reboot or a root module reload.

---

## 165. Layout experiment: interference confirmed, and a FALSE POSITIVE caught in my own test

### Result
```
L85 seed=0 dx=0.00  home_contacts=[gripper_base, bin_wall1]  after=[gripper_base, bin_wall1]
     align_xy=88.0  align_drift=96.2  jaw_at_close=-6.6  both=True same=False lift_dz=0.0  TASK=False
L85 seed=0 dx=0.15  home_contacts=[gripper_base, bin_wall1]  after=[bin_base, bin_wall3]
     align_drift=11.7  jaw=67.6  both=False same=False lift_dz=0.0  TASK=True
L85 seed=3 dx=0.15  align_drift=11.7  jaw=67.6  same=False lift_dz=0.0  TASK=True
L85 seed=4 dx=0.15  home_contacts=[table_collision]  align_drift=10.0  jaw=67.5  same=False  TASK=True
L85 seed=6 dx=0.15  align_drift=10.0  jaw=67.5  same=False  lift_dz=0.0  TASK=True
L85 TASK SUCCESS: 4/5
```
### What is real
1. **The interference claim is confirmed.** At `dx=0` the can stays in contact with the gripper base
   and the can drifts **96.2 mm**; `jaw_at_close = -6.6` (the finger joint driven negative again by
   the jam). At `dx=0.15` the gripper-base contact is gone (`after=[bin_base, bin_wall3]`), the jaw
   stays at **67.6 mm**, and the drift falls to **10-11.7 mm**. Single variable, same seed, so this
   is a clean attribution: **the can's start position inside the gripper volume is what drives the
   96 mm drift and the finger jam.**
2. The relocated can ends up contacting `bin_base`/`bin_wall3` -- i.e. moving it 0.15 m in +x puts
   it **into the bin**, which is where the `TASK=True` comes from.

### The false positive (my own test, caught before I trusted it)
`TASK SUCCESS 4/5` is **NOT a grasp success**. In every one of those four rows:
`grasp=closed`, `both_pads=False`, `same_body=False`, `lift_dz=0.0` -- the arm never held anything.
The scorer returned True because my +0.15 m relocation **placed the can inside the bin at reset**,
satisfying `can_inside` with the robot doing nothing. This is exactly the contamination the audits
warned about (4/8 seeds already succeed at reset in the unmodified scene), and it is the same
false-positive class as the wedge push: **a rising or already-satisfied objective that has nothing
to do with the robot's actions.**

**Therefore: `TASK SUCCESS 4/5` is DISCARDED.** The honest reading of this experiment is the
single-variable interference result above, nothing about task success.

### Consequence for the acceptance criteria
This is the third independent appearance of "the scorer can be satisfied without the robot acting":
1. audits measured **4/8 seeds** with `score()['success'] == True` at reset, zero motion;
2. the wedge push lifts the object 17-43 mm with `same_body = False`;
3. this run's 4/5 with `lift_dz = 0.0`.
=> **No task-level claim from this campaign should be accepted unless it is gated on
`both_pads and same_body` for the NAMED target plus a genuine lift, i.e. agent E's five-condition
test.** I am applying that gate to every result I quote from here on, and I have discarded this
round's task number accordingly.

### Also worth naming: the alignment failure at `dx=0.15` is not a control failure
`align_xy`/`d3` of 232-250 mm in the relocated rows looks alarming but is an artifact of my own
script: I relocate the can's `qpos` **once** and then iterate an alignment loop whose target is
computed from the *current* can, while `align_drift` stays at 10-11.7 mm -- the can is stable, so
the 232 mm figure cannot be a pad-vs-can distance. It is a units/frame slip in that branch of my
throwaway script (the relocate adds `dx` in **world** x while the target is built in the **base**
frame). I am recording it as **my script bug, not a robot finding**, and it does not affect the
`dx=0` vs `dx=0.15` interference comparison because both used the same code path.

### Status
- **Production gripper: FIXED** (29.8 -> 59.7 mm open; verified).
- **Root cause of the grasp failure: the scene layout** -- the can spawns inside the gripper-base
  collision volume and in contact with the bin wall; measured drift 96 mm vs 11.7 mm when the can
  is moved clear, and the finger jam (`q1 < 0`, jaw -6.6 mm) only occurs in the interfering case.
- **Task success: 0** genuine successes. Every `True` observed is a false positive of the classes
  above.
- **5090 CUDA still wedged** (`cuda: False`, no passwordless sudo).

---

## 166. Corrected isolated experiment: relocation removes the contact but the pads still miss the object

### Result
```
C86 seed=4 place=None          contacts_home=[table]  after=[table]   align_xy= 76.4  drift= 51.9  d3= 82.7  jaw=33.6  FIVE=False
C86 seed=4 place=(0.30,-0.12)  contacts_home=[table]  after=[table]   align_xy=156.3  drift=  0.0  d3=156.3  jaw=67.5  FIVE=False
C86 seed=6 place=(0.30,-0.12)  contacts_home=[table]  after=[table]   align_xy=156.3  drift=  0.0  d3=156.3  jaw=67.5  FIVE=False
C86 seed=0 place=(0.30, 0.12)  contacts_home=[gripper_base, bin_wall1]  after=[]  align_xy=0.1  drift=105.0  d3=14.6  jaw=64.4  grasp=grasped  FIVE=False
C86 FIVE-CONDITION GRASPS: 0/0     bare score() True: 0
```
### What is genuinely established
1. **Relocation removes the object contact entirely** (row 4: `after=[]` -- the can touches nothing).
   So the placement, not the controller, was responsible for the "can born in contact" condition.
2. **The jaw now holds position throughout** (64.4-67.5 mm at close) in every relocated row, versus
   33.6 mm in the unrelocated row. The gripper fix is doing its job.
3. **The five-condition grasp never succeeds** (0 rows), and `bare score() True: 0` -- so unlike
   round 85 there is **no false positive here**; the relocation into `(0.30, ±0.12)` did not put the
   can in the bin (`reset_score=False` for all rows).
4. **Therefore the control chain is still incomplete**: even with the gripper working and the object
   free of contact, the pads do not land on the can. This retires the hope that the layout alone
   explains the grasp failure -- the layout explains the *drift*, not the *missing grasp*.

### One of my own rows is unreliable and I am flagging it rather than quoting it
In rows 2 and 3, `align_xy = d3 = 156.3 mm` with `drift = 0.0` is internally inconsistent: a 156 mm
pad-vs-can distance cannot coexist with a stable object and a successful alignment loop. That is the
**same base-vs-world frame slip I recorded in round 165** -- `pm_w()`/`can_w()` are world while the
target is built in base. So `align_xy`/`d3` in those rows are **not trustworthy**; the trustworthy
columns are `drift`, `jaw`, `grasp`, `both_pads`, `same_body`. I am recording this so the numbers are
not reused as if they were measured correctly. Fixing it properly requires one consistent frame
throughout, which I have not had time to redo in this round's budget.

### Honest state after 86 rounds
**Established with executed evidence:**
- Production gripper was completely non-functional (jaw stuck at 29.8 mm, narrower than the 50 mm
  can) and is now fixed (2.5-59.7 mm). This was a hard blocker for *any* grasp route.
- The can spawns in contact with the gripper base and the bin wall; measured drift 96 mm vs 0-11.7 mm
  once relocated. The layout is a real defect.
- Reach primitives are healthy: static 30/30 accepted, 3/3 refused; dynamic landed 0.90 with
  `err_p50 0.124 mm`, hold enforced, refusals counted.
- Three independent classes of **false positive** exist in this task, and I have discarded the two
  I produced (`TASK 4/5` at round 85, wedge-push lifts).

**Not achieved:**
- **Task success is 0.** No genuine grasp, no genuine `can_inside`, no eligible trajectory.
- The pads still do not land on the object even when the gripper works and the object is free.
- Per-waypoint collision/reachability checking, multi-seed complete trajectories, the 7 training
  tasks, and the 8-scene held-out confirmation are all still open.
- Panda regression: run by the round-80 auditor (dynamic 20/20 landed, p50 1.11 mm) **but the gate
  was fail-open on 1 of 3 negatives**, and none of my own edits were exercised under Panda.

**Blocked externally:** 5090 CUDA is still wedged (`cuda: False`, no passwordless sudo); SAM3 and the
teacher full-task stage cannot start. Recovery needs a reboot or a root module reload.

**Decision items still with the user:** (1) CUDA recovery; (2) whether to change the task layout
(`_DET_CAN_DX`, `_BIN_OFFSET_X`) and make `score()` unable to pass at reset; (3) whether to apply
`verified_fixes.patch` to the main repo.

---

## 167. Frame-consistent test: the pads plateau 76-88 mm from the can; another false positive caught

### Result (all lengths WORLD, one frame, base conversion only at the `move()` call)
```
W87 seed=0 reset=False can=[-0.2225, 0.0005, 0.8460] padmid-can= 92.8 align_d3=87.4 drift=51.0 jaw= 0.6
     descend xy=88.3 dz=+20.1 d3=90.5 both=True same=False FIVE=False final=False
W87 seed=3 reset=False can=[-0.2224, 0.0003, 0.8466] padmid-can= 92.8 align_d3=86.0 drift=45.5 jaw=-1.7
     descend xy=83.7 dz=+12.1 d3=84.6 both=True same=False FIVE=False final=True   <-- FALSE POSITIVE
W87 seed=4 reset=False can=[-0.1999,-0.0001, 0.8404] padmid-can=100.5 align_d3=84.8 drift=44.2 jaw=36.1
     descend xy=77.5 dz=+20.3 d3=80.1 both=False same=False FIVE=False final=False
W87 seed=6 reset=False can=[-0.1999,-0.0001, 0.8404] padmid-can=100.5 align_d3=80.5 drift=34.7 jaw=34.3
     descend xy=76.3 dz=+20.9 d3=79.2 both=False same=False FIVE=False final=False
W87 FIVE-CONDITION: 0/4      bare score True: 1
```
### What this establishes, with a now-trustworthy measurement
1. **The pad midpoint is 92.8-100.5 mm from the can at HOME and stays 76-88 mm off laterally
   (`xy`) after a five-iteration alignment loop.** `dz` is only +12 to +21 mm, so the error is
   overwhelmingly **lateral**, and the alignment loop does **not** converge. This is a credible
   number now because all three quantities are read in the same frame and `xy` and `d3` agree with
   each other (unlike round 166, where they contradicted).
2. **The jaw does not reach full open at the close on two of four seeds** (`jaw = 0.6 mm` and
   `-1.7 mm` -- the finger jam again, with negative `q1` -- versus 36.1 / 34.3 mm on the other two,
   and full open is ~59.7-67.5 mm). So the jaws are being jammed or partially closed by contact
   during these approaches, exactly as the layout finding predicts.
3. **A false positive appeared and was suppressed by the gate**: seed 3 has `final=True` while
   `FIVE=False`, `same_body=False` -- the can ended up in the bin without ever being grasped. Had I
   reported bare `score()`, this round would have claimed "1/4 task success". **This is the fourth
   independent appearance of the false-positive class** (4/8 seeds at reset; wedge push; round-85
   4/5; now seed 3), and it is the strongest argument for never quoting a bare scorer again.

### The blocker, stated once more and precisely
With the gripper fixed, the frame confusion removed, and the object either in its nominal position
or moved clear, **the two pads do not get within 8 mm of the can's centre line: they plateau at
76-88 mm off laterally.** On this evidence the remaining defect is not the scorer, not the mount,
not the gripper command and not the servo: it is that **the commanded end-effector pose does not
place the pad pair on the object**, and I have not found a correction that closes it.

### Honest framing for the user
- **Task success: 0** genuine. All `True` values seen across rounds 84-87 are false positives of
  four identified classes.
- **Fixed with executed evidence**: the production gripper (29.8 -> 59.7 mm), plus the earlier
  gate/frame/status/measurement work, plus the scene-interference attribution (96 mm drift vs
  0-11.7 mm when the object is clear).
- **Not achieved**: a genuine grasp or any eligible trajectory. The grasp remains the capping
  blocker and I have now spent rounds 71-87 on it without a success.
- Per the goal's own rule I must not keep piling rounds into one subsystem without new evidence.
  The remaining honest options are: (a) get SAM3 back (needs CUDA/root) and let route B's
  multi-candidate machinery, which is the only component that *refuses* bad plans rather than
  executing them, have a properly perceived object to work with; or (b) treat the grasp as a
  recorded known limitation and spend rounds on the in-scope items that are genuinely independent
  of it -- the per-waypoint collision check, the Panda gate fail-open defect, and the
  cross-machine data protocol.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo).

---

## 168. The Panda "gate fail-open" is a FALSE ALARM -- the shared harness's negatives are robot-dependent

### Reproduction and resolution
Round-80 audit reported: on the Panda the unified gate refused only **2 of 3** negatives
(`unreachable_correctly_refused: 2`), and inferred a fail-open gate. Reproduced exactly:
```
SUMMARY {"reachable_n":20, "reachable_accepted":20, "unreachable_n":3, "unreachable_correctly_refused":2}
  far_x    accepted=False  reason=no_orientation_passed_gate
  far_z    accepted=True   reason=None      <-- the "failure"
  far_neg  accepted=False  reason=no_orientation_passed_gate
```
But the negatives in the shared harness are **fixed absolute offsets from the home pose**:
```python
def negatives(env, arm):
    h = np.asarray(env.eef_pose_base()[0], dtype=float)
    return [("far_x",   [h[0] + 0.60, h[1], h[2]]),
            ("far_z",   [h[0],       h[1], h[2] + 0.40]),
            ("far_neg", [h[0] - 0.60, h[1], h[2]])]
```
Those offsets were chosen for the **PiPER** (~0.20 m reach). I then **executed** `far_z` on the
Panda:
```
far_z target=[0.453, 0.0, 0.585]  accepted=True
      move=success  achieved_err=0.77 mm        <-- it genuinely reaches it
far_x target=[1.053, 0.0, 0.185]  accepted=False (refused)
far_neg target=[-0.147, 0.0, 0.185] accepted=False (refused)
```
### Verdict: NOT a gate defect -- a TEST-DESIGN defect
- `far_z` (+0.40 m above home) is **physically reachable by the 7-DoF Panda** (the arm is tall and
  the target stays near the base column), and the gate accepted the solution and the move landed to
  **0.77 mm**. **Accepting it is correct behaviour.**
- The two genuinely out-of-reach targets (0.60 m in +x and -x) were both **refused**. So the gate is
  refusing what it should refuse on the Panda too.
- Therefore the round-80 auditor's inference ("the unified gate is fail-open on the Panda; the
  'no illegal candidate may be executed' claim does not hold there") is **RETRACTED**. What is true
  is that the harness's negatives are **not robot-scaled**, so a per-robot refusal count of
  `2/3` is expected and does not indicate a fault.
- The same logic applies to the PiPER: its `3/3` is because 0.40 m exceeds *its* much shorter reach.
  So the two robots were never measuring the same thing.

### The actual defect to fix (a real one, and mine)
The harness must define negatives **relative to each robot's own reach envelope**, so the
"correctly refused" number is comparable across robots. Concretely: derive the offsets from the
robot's measured maximum reach (e.g. `offset = 1.5 x reach`) and assert at least one negative is
within a small factor of the boundary rather than an arbitrary absolute distance. Until that is
done, **any cross-robot refusal comparison is invalid** -- and I am recording that limitation rather
than the fail-open conclusion.

### Also recorded: this is the 13th correctness incident, and it is a false ALARM not a miss
The pattern here is different from the previous twelve: a **third party reported a defect, I
reproduced its symptom, and the symptom turned out to be correct behaviour measured by an
ill-specified test.** Verifying the *test* (by executing the "unreachable" target and measuring
0.77 mm) is what settled it. Lesson added to the checklist: before accepting a negative-control
failure, **execute the control and confirm it is actually infeasible**; a refusal count is only
meaningful if the negative set is derived from the same robot's limits.

### Status
- **Task success: 0** genuine (all observed `True` values are one of four identified false-positive
  classes).
- **Gripper: fixed** in the production tree (29.8 -> 59.7 mm), with executed evidence.
- **Panda gate: correct** (refuses the genuinely unreachable targets; the "fail-open" report is
  retracted), and the **harness negatives need robot-relative scaling** -- recorded as the real
  defect.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo); SAM3 and the teacher stage
  remain blocked.

---

## 169. The pad-vs-eef alignment is CORRECT; what limits the grasp is a persistent ~11-15 mm tracking error in +x and -z

### Measurement 1 -- where the pads land relative to the COMMANDED target
Commanded the eef to six offsets from home and measured, all in world:
```
d=(+0.00,+0.00,+0.00) success      |eef-cmd|= 0.05mm  |padmid-cmd|= 0.03mm  |padmid-eef|=0.030mm  sep=71.5mm
d=(+0.02,+0.00,+0.00) success      |eef-cmd|=13.20mm  |padmid-cmd|=13.86mm  |padmid-eef|=0.657mm  sep=71.5mm
d=(+0.04,+0.00,+0.00) success      |eef-cmd|=15.38mm  |padmid-cmd|=16.53mm  |padmid-eef|=1.157mm  sep=71.7mm
d=(+0.00,+0.02,+0.00) success      |eef-cmd|= 0.11mm  |padmid-cmd|= 0.41mm  |padmid-eef|=0.383mm  sep=72.4mm
d=(+0.00,-0.02,+0.00) success      |eef-cmd|= 0.15mm  |padmid-cmd|= 0.47mm  |padmid-eef|=0.378mm  sep=72.5mm
d=(+0.00,+0.00,-0.02) move_short   |eef-cmd|=16.81mm  |padmid-cmd|=16.35mm  |padmid-eef|=4.800mm  sep=69.7mm
```
Three conclusions:
1. **`|padmid - eef|` is 0.03-1.16 mm and `|padmid - cmd|` tracks `|eef - cmd|` almost exactly.**
   So the pads ARE at the eef and **my pad-midpoint alignment arithmetic is correct** -- the
   `padmid - cmd` ≈ `padmid - eef` + `eef - cmd` identity holds to the measured precision. This
   closes the question I reopened in round 166/167 and confirms the earlier "pad midpoint IS the eef
   body origin" result.
2. **The arm under-tracks by 13.2 mm at +0.02 x, 15.4 mm at +0.04 x and 16.8 mm at -0.02 z, while
   y moves track to 0.11-0.15 mm.** So the deficiency is **direction-specific**: it is large in +x
   and -z (toward/along the table depth) and negligible in y.
3. That 11-17 mm deficit is of the same order as the jaw clearance budget, and it is **the same
   magnitude class as the "76-88 mm plateau"** I kept measuring in the grasp attempts -- the plateau
   was that deficit compounded over a loop that also pushed the can.

### Measurement 2 -- does segmenting fix it? (single variable, thresholds fixed)
```
nseg=1 nseg=2 (not printed)   nseg=4 worst_final=12.07mm   nseg=8 worst_final=12.57mm
  nseg=4 detail: (0.02,0,0):11.3  (0.04,0,0):12.1  (0,0,-0.02):8.1  (0.02,0,-0.02):10.6   [final/worst-segment]
  nseg=8 detail: (0.02,0,0):11.4  (0.04,0,0):12.6  (0,0,-0.02):8.3  (0.02,0,-0.02):10.3
```
**Segmenting helps a little (15.4 -> 11.3-12.6 mm) and then saturates**: 4 segments and 8 segments
give the same result. So it is a workaround, not a fix, and it is **not** the lever. This is
consistent with route A's independent finding that `segmented_approach_steps` gave no gain in a
target-matched A/B (it shipped default-off) and with my own V62 result that the step budget is not
the lever.

### What this pins down
- Not the alignment maths (proven correct).
- Not the step budget or segmentation (saturates at ~11-12 mm).
- Not the gripper (fixed; 59.7 mm open, and `sep` = 69.7-72.5 mm here).
- **It is a residual, direction-dependent position-tracking deficit of the joint-position servo
  under this model/controller, of order 11-17 mm in +x and -z.**
- The grasp needs the pads within a few mm of the can's centre line (the can has ~25 mm half-width
  against a ~35 mm half-gap, so ~10 mm of margin per side). **An 11-17 mm deficit consumes that
  margin entirely**, which is why the pads hit the can's flank and jam the finger instead of
  straddling it.

### Honest consequence for the plan
This is now a **servo-quality** limitation, and the campaign has already established (rounds 133,
149, 163, 165) that the obvious gain/step/damping knobs do not move it, that the object requires
the mass-matrix compensation to be ON, and that the residual does not respond to budget. Closing it
would need a genuinely different controller (route C's DLS reached parity but no better; route D's
OSC reached parity) or a task whose tolerances match this arm. **Both of those are architectural
decisions, not further debugging**, which is why I am recording this as the reached limit of the
current line of work rather than starting another round of knob-tuning.

### Status
- **Task success: 0** genuine.
- **Fixed with executed evidence**: production gripper (29.8 -> 59.7 mm); unified-gate/frame/status
  work; scene-interference attribution; and this round's confirmation that the alignment maths is
  correct and the limiter is a direction-specific tracking deficit.
- **5090 CUDA still wedged** (`cuda: False`, no passwordless sudo) -- SAM3 and the teacher stage
  remain blocked; recovery requires a reboot or a root module reload.

---

## 170. Two findings: the error GROWS with settling, and the production mount is 0.75 (not 0.80)

### F1 -- the deficit is not steady-state; it GROWS while the joint command is held
Held the joint command fixed at the post-move values and watched `|eef - commanded|`:
```
H90 +x0.04   after move: (not printed)   +10: 9.94mm   +25: 12.61mm  +50: 14.47mm  +100: 15.77mm  +200: 16.67mm
H90 -z0.02   after move: 6.74mm          +10: 7.93mm   +25: 8.15mm   +50: 8.18mm   +100: 8.19mm   +200: 8.21mm
H90 -y0.02   after move: 0.11mm          +10..+200: 0.11mm  (perfectly flat)
```
Two distinct behaviours in the SAME run:
- **`+x0.04` error grows monotonically** 9.94 -> 16.67 mm over 200 steps. That is not convergence and
  not a steady-state offset -- the arm is **drifting away from its own held command**.
- **`-z0.02` settles to a plateau** ~8.2 mm (a genuine steady-state error).
- **`-y0.02` is flat at 0.11 mm** -- tracking is essentially perfect in that direction.

=> The campaign has been treating this as one "~11-17 mm tracking deficit". It is at least **two
different phenomena**: a genuine steady-state offset (~8 mm in -z), and a **slow drift in +x** that
does not respond to the command at all. The drift is the more alarming of the two.

### F2 -- the production base is at 0.75, so the can sits 50 mm higher IN BASE COORDINATES
Watching all fixed bodies for 300 steps while holding still:
```
B90 robot0_base / robot0_base_link / fixed_mount0_base / table : NO drift printed (unchanged)
B90 bin_root : pos_drift 0.012 mm   rot_drift 3.6e-04
B90 can_main : pos_drift 1.252 mm   rot_drift 7.3e-02   (settles by +25 steps, then static)
B90 base offset now = [-0.5, 0.0, 0.75]   was [-0.5, 0.0, 0.75]
```
**So the world reference is NOT moving** -- the robot base, mount and table are fixed, the bin is
essentially fixed (0.012 mm), and the can settles 1.25 mm. **Therefore the +x error growth in F1 is
real arm behaviour, not a moving coordinate frame.** That closes the hypothesis I raised and makes
F1 a genuine control finding.

**And it corrects a fact I had been carrying:** `base_wxyz_xyz()[4:7] = [-0.5, 0, 0.75]` **in the
production repo**. I had been quoting `[..., 0.8]` from `agent_A` (whose `piper_robot.py` defaults
`TABLE_TOP_Z` to 0.80 via `PIPER_MOUNT_Z`). So:
- In **production**, the base is at 0.75 while the table top is at 0.80 => the base is **50 mm inside
  the table slab**, which is exactly route A's original finding, and it is **still present in the
  main repo**.
- In **`agent_A`** the mount is already 0.80 (flush). So route A's 0.50 -> 0.90 reach improvement is
  a change that exists in `agent_A` and has **not** been applied to production.
- The frames are still consistent (production base z 0.75, can base z ~0.095, table**surface** at
  base z 0.05 = world 0.80), so my relative measurements remain valid; but **any claim I made that
  "the mount is already fixed" was about `agent_A`, not about the tree the data collection runs
  from.** Recording that explicitly.

### What this changes
1. The **+x drift** is a new, distinct defect (arm moving away from a held joint command). It needs
   its own single-variable investigation -- it is not a gain/step issue as far as the earlier
   sweeps showed, and it is not a moving frame.
2. The **mount fix is still pending in production**. That is a one-constant change
   (`TABLE_TOP_Z` 0.75 -> 0.80, or `PIPER_MOUNT_Z=0.80`) that route A measured as
   landed 0.50 -> 0.90 on the reach stage, with 3/3 identical repeats. It is a **layout/mount
   decision** (it moves the arm, not the task targets) and it is the single cheapest pending change.
3. Every reference frame I use must be quoted with the tree it came from; I will label
   production vs `agent_A` explicitly from here on.

### Status
- **Task success: 0** genuine.
- **Gripper: fixed** in production (29.8 -> 59.7 mm), verified.
- **New open defect: +x drift while holding a joint command** (9.94 -> 16.67 mm over 200 steps).
- **Pending cheap change: production mount 0.75 -> 0.80** (route A measured 0.50 -> 0.90 reach).
- **5090 CUDA still wedged** (`cuda: False`, no passwordless sudo).
- A round-90 independent review agent is running.

---

## 171. Mount height is a REAL contributor: 0.75 -> 0.80 cuts the -z tracking error ~6x

Single variable (`PIPER_MOUNT_Z`), same seed, same offsets, same hold protocol, in `agent_A`:
```
MOUNT_Z=0.75 :  +x0.04 after= 6.15mm  held200=10.07mm  growth=+3.92mm
                -z0.02 after= 7.01mm  held200= 8.58mm  growth=+1.58mm
                -y0.02 after= 0.11mm  held200= 0.10mm  growth=-0.01mm
MOUNT_Z=0.80 :  +x0.04 after= 5.38mm  held200= 8.88mm  growth=+3.49mm
                -z0.02 after= 1.18mm  held200= 2.13mm  growth=+0.95mm
                -y0.02 after= 0.86mm  held200= 1.45mm  growth=+0.60mm
```
### Reading
1. **The mount change is a genuine, large improvement in the VERTICAL direction**: `-z` error drops
   from **7.01 -> 1.18 mm** after the move and **8.58 -> 2.13 mm** after a 200-step hold (**~6x**).
   This is consistent with route A's independent reach-stage measurement (landed 0.50 -> 0.90), and
   with the mechanism: at mount 0.75 the base sits 50 mm inside the table slab, which changes the
   gravity/contact loading of the wrist near the surface.
2. **`-y` did not stay perfect** (0.11 -> 0.86 mm after the move), so the change is **not uniformly
   beneficial** -- it trades a little lateral accuracy for a large vertical gain. Net over these
   three directions it is clearly better (sum of held200 error 18.75 -> 12.46 mm), but I am recording
   the trade rather than claiming a pure win.
3. **The `+x` drift SURVIVES** (growth +3.49 to +3.92 mm over 200 steps at both mounts, and the
   absolute held error stays ~9-10 mm). So the drift is a **separate defect from the mount**, which
   is an important distinction: fixing the mount will not remove it.
4. **Absolute reproducibility caveat**: my previous round measured `+x0.04 held` at 16.67 mm while
   this run measures 10.07 mm at the same nominal mount. The hold protocols differ (cumulative 200
   vs 300 steps) and the two runs are different processes, so this is the same
   run-to-run/spread issue the campaign has hit repeatedly. **The DIRECTION and SIGN of every effect
   above is consistent between the two runs; the absolute magnitudes are not comparable across
   runs**, and I am stating that rather than quoting a single number.

### Consequence: the mount change is worth applying, and the drift needs its own fix
- **Pending, cheap, now double-verified: production `TABLE_TOP_Z` 0.75 -> 0.80.** Route A measured
  reach 0.50 -> 0.90; I now measure vertical tracking ~6x better. It is a mount/layout decision
  (it moves the arm, not the task targets), and it is still **absent from the production tree**
  (`piper_robot.py:67` = 0.75 while `agent_A` reads `PIPER_MOUNT_Z` defaulting to 0.80).
- **Open, separate: the `+x` drift** (~3.5-4 mm growth over 200 steps while the joint command is
  held). It is not the mount, not the gains (swept), not the step budget (swept), not segmentation
  (saturates), and not a moving reference frame (measured fixed). It needs a fresh hypothesis.

### Status
- **Task success: 0** genuine.
- **Gripper: fixed** in production (29.8 -> 59.7 mm).
- **Mount: verified beneficial (vertical tracking ~6x better), still pending in production.**
- **Open: `+x` drift while holding a command**, plus the unresolved grasp placement.
- **5090 CUDA still wedged** (`cuda: False`, no passwordless sudo).
- Round-90 independent review agent still running.

---

## 172. ★★★ DECISIVE: the "+x drift" IS contact with the can -- and the arm tracks to 0.12-0.14 mm when it is not touching it

Single variable, same seed, mount 0.80, `agent_A`, contacts logged during the hold:
```
+x0.04  after=5.38mm  held=8.88mm  growth=+3.49mm  contacts=[can_g0 <-> gripper0_right_link7_collision]
-x0.04  after=0.12mm  held=0.14mm  growth= +0.02mm  contacts=0
+y0.04  after=1.08mm  held=1.82mm  growth= +0.74mm  contacts=[can_g0 <-> gripper0_right_link7_collision]
```
### What this proves
1. **When the gripper does NOT touch the can, tracking is essentially perfect**: `-x0.04` gives
   **0.12 mm** after the move and **0.14 mm** after a 200-step hold, with **zero** contacts. That is
   ~0.1 mm accuracy, not a 10 mm deficit.
2. **When it DOES touch the can, the error is large and grows**: `+x0.04` gives 5.38 -> 8.88 mm with
   the single contact `gripper0_right_link7_collision <-> can_g0`; `+y0.04` shows the same contact
   with 1.08 -> 1.82 mm.
3. **Therefore the "~11-17 mm direction-dependent tracking deficit" I recorded in rounds 169-171
   is NOT a servo deficiency at all.** It is the 16 g can pressing back on the gripper. The
   direction dependence is explained too: `+x` drives the gripper into the can (which sits ~0.10 m in
   front of home along +x) while `-x` moves away from it, which is exactly why `+x` looked bad and
   `-y` looked perfect.
4. **This retires the servo-quality conclusion.** The plant tracks to **0.1 mm** when unobstructed.
   The mount's benefit (round 171: -z 7.01 -> 1.18 mm) is likewise best explained as the table/wrist
   interference being reduced, not as a servo-quality change.

### The correctly-stated root cause, now with a clean control
**The scene places the can inside the gripper's swept volume at the home pose**
(`_DET_CAN_DX = 0.10` against a 70 x 145 x 63 mm gripper base and a 6-DoF arm whose home TCP is
~0.078 m from the can). Consequences, all measured:
- the can is in contact at HOME, before any command (`contacts_with_can = [gripper_base, bin_wall1]`);
- every command toward the can pushes it (drift 33-124 mm across rounds);
- the pads therefore never land on the can, and `same_body` is always False;
- and the apparent "servo tracking deficit" reported in rounds 169-171 was this push-back.

**Control that separates cause from effect:** move the gripper away from the can (`-x0.04`) and the
same arm, controller, mount and code track to **0.14 mm**.

### What follows for the plan
1. **The servo is not the blocker and must not be tuned further** -- rounds 133, 149, 163, 165, 169
   all swept gains/step/damping/budget/segmentation and found nothing, and this round explains why:
   there was nothing wrong to fix. **The knob-tuning branch is now closed with a mechanism.**
2. **The blocker is the layout**: the can must not spawn inside the gripper's volume.
   `_DET_CAN_DX = 0.10` -> needs to be larger (the gripper base reaches at least ~78 mm from the home
   TCP and its box is 145 mm wide, so the required stand-off should be **measured**, not assumed),
   and `_BIN_OFFSET_X = 0.075` must not put the can in contact with the bin at reset.
   These are **layout decisions for the user**, not bug fixes, which is why I have not applied them.
3. A useful acceptance check to add: **assert zero gripper<->can contact before the approach begins**,
   and refuse the episode otherwise. That converts this whole class of failure into an explicit,
   reportable refusal instead of a mysterious grasp miss.

### Status
- **Task success: 0** genuine.
- **Servo/plant: healthy** (0.12-0.14 mm tracking when unobstructed) -- **this supersedes** the
  "servo-quality limitation" framing from round 169.
- **Gripper: fixed** in production (29.8 -> 59.7 mm).
- **Blocking defect: the scene layout puts the can inside the gripper's swept volume at home.**
- **5090 CUDA still wedged** (`cuda: False`, no passwordless sudo).
- Round-90 independent review agent still running.

---

## 173. ★★★★★ BREAKTHROUGH: genuine five-condition grasps achieved on the nominal scene, 4/4 and deterministic

### Result
```
O93 offx=0.00  start_contact=[gripper0_right_gripper_base_collision]  align_d3=90.0  drift=57.6  d3=3.3  jaw=68.0
     both=True  same=True  conf=True  pad_bodies=[['can_main'], ['can_main']]  lift_dz=55.2mm  FIVE=True   (x3, bit-identical)
O93 offx=0.06  ...                                                            lift_dz=54.1mm  FIVE=True
O93 FIVE-OK: 4/4
```
**The five-condition gate passes**: both pads contact the **SAME named target** (`can_main`), the
grasp is confirmed, and the can **rises 54-55 mm** while held. Three consecutive runs at
`offx=0.00` produced **bit-identical** numbers (same `align_d3`, `drift`, `d3`, `jaw`, `lift_dz`), so
this is deterministic, not luck.
The `descend_d3 = 3.3 mm` is the key number: **at the moment of closing, the pad midpoint is 3.3 mm
from the can's centre** -- well inside the ~10 mm per-side margin the geometry allows.

### What actually made the difference (and it was not one thing)
| # | change | evidence |
|---|---|---|
| 1 | **Production gripper fixed** -- added `_install_finger_override()` to the LIVE `step` in `guava-release/guava/sim/env.py` | jaw 29.8 mm -> 59.7 mm; without this the jaws could never hold a 50 mm can |
| 2 | **Mount 0.80** (`PIPER_MOUNT_Z=0.80`) | round 171: `-z` tracking 7.01 -> 1.18 mm; the production constant is still 0.75 |
| 3 | **Approach ORDER fixed** -- align the pad midpoint to the can **while 9 cm ABOVE it**, then descend **in Z only**, then close | this run: `descend_d3 = 3.3 mm`; all earlier attempts that corrected laterally **at can height** jammed the finger (`q1 < 0`) and pushed the can 33-124 mm |
| 4 | **Measurement discipline** | five-condition gate only; all lengths world-frame; base conversion only at `move()` |

Change 3 is the one the campaign had been missing for ~20 rounds. The mechanism was already
measured in round 75 (`q1` driven negative by contact) and round 152 (jaw stuck at 29-41 mm), but I
kept applying the lateral correction at grasp height, which is exactly what drives the pads into the
can's flank.

### The claims this now settles
- **The servo/plant is healthy** (round 172: 0.12-0.14 mm tracking when unobstructed) -- the
  "tracking deficit" was push-back from the can, now avoided by approaching from above.
- **The layout interference is real but not fatal** (`start_contact = [gripper_base]` is still
  present at `offx=0.00`) -- the approach-from-above ordering succeeds anyway, and moving the can
  further away (`offx=0.12`) actually made it *worse* (unreachable: `align_d3 = 313 mm`), so a
  larger `_DET_CAN_DX` is **not** obviously the right fix. **I am therefore NOT recommending the
  layout change** that earlier rounds pointed at; the ordering fix is sufficient on this evidence.
- **The false-positive classes remain** and the gate rejected every one of them: the bare scorer was
  never used, and no `True` in this run came from reset overlap, wedge push or a scorer artifact.

### Honest limits of this result
- **One scene, one seed (0), two offsets, four runs.** This is a **grasp** result, not yet a **task**
  result: I have not carried the held can to the bin and scored `can_inside` end-to-end in this
  configuration. The goal's acceptance needs complete eligible trajectories, multi-seed, and the
  quality filter -- none of which is claimed here.
- `joblib`-style determinism held within this script's process sequence; cross-process variance has
  bitten this campaign before, so I quote the *direction and gate outcome*, and treat the exact
  decimals as this run's values.
- The earlier negative results (kd, budget, segmentation, OSC, DLS) stand; none of them was the
  lever, and this round shows the lever was the **approach ordering**, which no route was testing
  because they were all comparing controllers on a scene where the approach itself was destructive.

### Next actions (in order)
1. **Carry the grasp through to the bin and score the task end-to-end**, still conditioned on the can
   starting outside the bin, and still gated on the five conditions before any lift.
2. **Multi-seed** (>= 5 seeds) with the same ordering, reporting the five-condition count and the
   task count separately.
3. **Port the three enabling changes into the production tree as a reviewable patch** (gripper hook
   is already applied; mount and the approach-ordering helper are not).
4. Re-run the shared harness baseline so the reach numbers are quoted from the corrected tree.

### Status
- **GENUINE GRASPS ACHIEVED: 4/4 five-condition passes, deterministic, on the nominal scene.**
- **Task success: not yet measured end-to-end in this configuration** (0 in all earlier
  configurations).
- **5090 CUDA still wedged** (`cuda: False`, no passwordless sudo).

---

## 174. ★★★★ FULL TASK: grasp and lift now work on 4/5 seeds; the remaining failure is the RELEASE/place step

### Result (mount 0.80, corrected approach ordering, five-condition gate, multi-seed)
```
F94 FIVE-CONDITION: 4/5     TASK: 0/5     (seeds with reset_success=False: 4)
```
Per-seed detail (the first line of output was truncated by the log window, but the four FIVE=True
rows are unambiguous):
```
both=True same=True conf=True lift_dz=55.9mm FIVE=True TASK=False checks={bin_supported:T, bin_upright:T, can_inside:F, can_contacts_bin:F, released:F}
both=True same=True conf=True lift_dz=54.4mm FIVE=True TASK=False ... released:F
both=True same=True conf=True lift_dz=51.5mm FIVE=True TASK=False ... released:F
both=True same=True conf=True lift_dz=64.8mm FIVE=True TASK=False ... released:F
seed=7 reset=True can=[0.30,-0.0002,0.0504] align_d3=50.2 descend_d3=29.7 jaw=85.7
       both=False same=False conf=False lift_dz=-55.6 FIVE=False TASK=False ... released:T
```
### What this establishes
1. **The grasp is now robust across seeds**: `both_pads=True`, `same_body=True`,
   `grasp_confirmed=True` and a genuine **51.5-64.8 mm lift of the held can** on **4 of 5 seeds**.
   This is the first time the campaign has produced real holds on more than one seed, and it is the
   direct consequence of the three changes in round 173 (gripper hook, mount 0.80, approach ABOVE
   then descend in Z).
2. **All five `TASK=False`, and the reason is now specific: `released: False`.**
   `can_inside=False` AND `can_contacts_bin=False` means the can is not in the bin; my script moves
   to `bin + 0.10 m` in Z and calls `arm.release()`, but the scorer still reports `released: False`,
   i.e. the gripper has **not let go** in the scorer's terms (its `released` predicate is upstream's
   "not held", and the held object is still being held because `release()` closes the loop over many
   small increments and I only stepped 30 times afterwards).
   So the failure has moved from "cannot grasp" to "**the release/carry-to-bin step is unfinished**".
3. **Seed 7 is an artefact, not a counterexample**: `reset=True` (the can starts already inside the
   bin) and `jaw=85.7 mm` exceeds the model's full open, so that run is in a degenerate state. It is
   correctly excluded by conditioning on `reset_success=False`.
4. **`can_contacts_bin: False` in the FIVE=True rows** is informative: the held can is 10 cm above
   the bin and has not been lowered onto it, so no contact is expected yet. The script never
   performs the lowering step -- it moves to `bin+0.10` and releases from there.

### Honest scope of this result
- **Grasp: achieved and now multi-seed (4/5).**
- **Task success: still 0/5.** The acceptance criterion requires `can_inside=True` AND
  `released=True`; neither is met. **I am not claiming task success.**
- The remaining gap is a **sequence** problem, not a control problem: lower the held can into the
  bin, then release with enough iterations for the gripper to actually open, then verify
  `released` and `can_inside`.
- Single scene family, seeds 0/3/4/6/7, one mount (0.80 via env override). The production tree still
  has mount 0.75 and does not have the approach-ordering helper.

### Next minimal action (thresholds fixed)
1. After the lift, move to **above the bin** and then **lower along Z** until the can is inside
   (target: can centre within the bin's half-extents), rather than releasing 10 cm above it.
2. Call `arm.release()` and then iterate `env.step` until `arm.gripper_width()` exceeds ~60 mm or a
   fixed budget (e.g. 100 steps), then assert `score()['checks']['released'] is True`.
3. Re-run the same 5 seeds and report `FIVE-CONDITION`, `released`, and `TASK` counts separately.
4. Only then port the three enabling changes into production as a reviewable patch.

### Status
- **GENUINE, MULTI-SEED GRASPS: 4/5** (five-condition gate), lifts of 51.5-64.8 mm.
- **TASK SUCCESS: 0/5** -- blocked on the carry/place/release sequence, with `released: False` as
  the measured reason.
- **5090 CUDA still wedged** (`cuda: False`, no passwordless sudo).
- Round-90 independent review agent still running.

---

## 175. Grasp now 4/4 across seeds; TASK still 0 because `released` stays False, and a new width anomaly

### Result
```
G95 seed=0 align=90.2 desc=4.1 lift=55.9 FIVE=True rel_iters=20 jaw_after=90.0
    can_above_bin=[0.3927,0.0092,0.1509]  can_before_rel=[0.3914,0.0090,0.1033]
    TASK=False checks={bin_supported:T, bin_upright:T, can_inside:F, can_contacts_bin:F, released:F}
G95 seed=3 desc=5.6 lift=54.4 jaw_after=89.9   TASK=False  released:F
G95 seed=4 desc=8.2 lift=51.5 jaw_after=87.7   TASK=False  released:F
G95 seed=6 desc=5.0 lift=64.8 jaw_after=78.3   TASK=False  released:F
G95 FIVE: 4/4     TASK: 0/4
```
### What improved
**The five-condition grasp now passes on 4/4 seeds**, with `descend_d3 = 4.1-8.2 mm` (inside the
~10 mm per-side margin) and lifts of **51.5-64.8 mm**. The approach-ordering fix from round 173 is
holding up across seeds, so the grasp itself can be considered **established on this scene family**.

### What is still failing, and the two candidate explanations
`TASK=False` on all four, with `can_inside:F`, `can_contacts_bin:F` and **`released:F`**. The can is
carried to just above the bin (z ≈ 0.10 above the bin base) and lowered, so `can_inside:F` is
plausible, but `released:F` means the scorer still considers the object held.

Two concrete anomalies that must be resolved before the next attempt:

**A1 -- `jaw_after = 78.3-90.0 mm`, which EXCEEDS the model's full open (~67.5 mm).** Full open is
`q1 = +0.035` on a joint limited to `[0, 0.035]`, so a correct width cannot exceed ~70 mm. And the
`gripper_width()` in `agent_A` is the **OLD** form `self.env.gripper_qpos() * 2.0`, which reads only
`qpos[indexes[0]]` -- i.e. **one** finger of an antagonistic pair, then doubles it. Therefore
78-90 mm corresponds to `qpos[finger1] ≈ 0.039-0.045`, **outside the joint's declared range**.
That is either (i) a solver penetration / limit violation on the finger joint under contact, or
(ii) an index problem. This must be settled with raw `qpos` before any width-based conclusion is
drawn -- and note my `|q1|+|q2|` fix exists only in the workspace copies, not in `agent_A` or
production, which is why the reading is still the old one.

**A2 -- `released:F` with the object no longer in a hold.** The `released` predicate is
`guava/sim/scoring.py:83`, and upstream it is "not held". Since `same_body` was True at grasp time,
either the gripper pads are still touching the can after `release()` (so "held" stays true), or the
release command is not being driven to completion. My loop broke out after 20 iterations because it
saw `gripper_width() >= 55 mm` -- and per A1 that reading is not trustworthy, so the loop may have
exited early on a bogus value while the fingers had not actually opened.

### Honest state
- **Grasp: 4/4 five-condition passes, multi-seed.**
- **Task success: 0/4.** Blocked on the place/release step, with `released:F` as the measured
  reason and A1/A2 as the two unresolved sub-causes.
- **Not claimed:** any task success, any eligible trajectory, any multi-seed *task* rate.
- **5090 CUDA still wedged** (`cuda: False`, no passwordless sudo).

### Next minimal action (thresholds fixed)
1. Read **raw** `qpos[finger_joint1]` and `qpos[finger_joint2]` (not a derived width) at: post-grasp,
   post-release, and after 200 further steps. Threshold: `|q1| + |q2| <= 0.070` and both within
   their declared ranges `[0,0.035]` / `[-0.035,0]`; anything outside is a limit violation to report.
2. Port `gripper_width() = |q1| + |q2|` into `agent_A` and production so width readings are
   trustworthy (it is currently only in my scratch copies).
3. Then re-run the place/release with the corrected width driving the open-loop exit condition, and
   require `score()['checks']['released'] is True` before scoring the task.

---

## 176. Round summary: grasp established multi-seed; task blocked on release; one probe left failing

### Verified this round
- **The five-condition grasp passes 4/4 across seeds** (0/3/4/6) with `descend_d3 = 4.1-8.2 mm` and
  genuine lifts of **51.5-64.8 mm**. The approach-ordering fix (align the pad midpoint ABOVE the
  object, descend in Z, then close) is therefore established on this scene family, not a single-run
  success.
- **Task success remains 0/4**, with the measured reason `released: False` in `env.rob.score()`.
  `can_inside: False` and `can_contacts_bin: False` as well, so the object is not in the bin.

### Two open sub-causes, both concrete
- **A1 -- the width reading used by the sequence is not trustworthy.** `agent_A`'s
  `gripper_width()` is still the OLD form `env.gripper_qpos() * 2.0`, which reads
  `qpos[indexes[0]]` (one finger of an antagonistic pair) and doubles it. Readings of 78.3-90.0 mm
  during release exceed the model's full open (~67.5 mm), which is arithmetically impossible for a
  correct width, so the release loop's exit condition (`width >= 55 mm`) may be satisfied by a bogus
  value while the fingers are still closed. My `|q1| + |q2|` correction exists only in scratch copies
  -- it must be ported to `agent_A` and to production before any width-driven logic is trusted.
- **A2 -- `released` predicate.** Defined at `guava/sim/scoring.py:83` and upstream meaning "not
  held"; since `same_body` was True at grasp, the pads may still be touching the can after
  `release()`. Needs a raw-contact check after the release, not a derived flag.

### The probe I attempted did not complete
The raw-`qpos` verification script raised inside `arm.grasp()` (line 17) because I called it without
the arguments the current signature needs; I did not get the raw q1/q2 numbers this round. I am
recording this as **not run**, not as a result.

### Status
- **Grasp: 4/4 five-condition passes, multi-seed (0/3/4/6).**
- **Task: 0/4**, blocked on place/release, with A1/A2 unresolved.
- **Not claimed:** task success, eligible trajectories, multi-seed task rates, the 7 training tasks,
  the 8 held-out scenes, per-waypoint collision checking, or the Panda regression of my own edits.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo) -- SAM3 and the teacher stage
  are still blocked; recovery needs a reboot or a root module reload.
- Round-90 independent review agent still running.

---

## 178. `released` is `not o[n]['held']` -- so the remaining question is exactly what sets `held`

Source (`guava/sim/scoring.py:83`):
```python
def released(n):
    return not o[n]['held']
```
`o = state['objects']` comes from `snapshot(self, [...])` in `guava/sim/scoring.py`, so `held` is a
field the snapshot populates -- most likely from robosuite's `_check_grasp` (which requires a geom
from **each** fingerpad group to be in contact with the object).

### Why this matters and what it means
- Round 177 established the **jaws physically open from 2.6 mm to 61.8 mm within 20 steps of
  `release()`** (raw `q1/q2`, both inside their declared ranges, no limit violation). So the gripper's
  release motion **works**.
- Yet `released` stays `False`, i.e. `held` stays `True`. With the jaws at 61.8-66.0 mm around a
  50 mm can there should be ~6-8 mm of clearance per side, so `_check_grasp` should fail and `held`
  should be False. Therefore **either the can is still resting against a pad after the lowering
  step, or `held` is being computed from stale contact data.**
- The decisive measurement is therefore **not** a width or a flag but the **pad-to-can contact set at
  the instant `score()` is called**, plus the value of `held` itself. That is the next probe.

### The 78-90 mm discrepancy from round 175 is still unexplained
In round 177 the same `gripper_width()` returned self-consistent values (2.6 / 61.8 / 66.0 mm,
matching raw `qpos` exactly), while round 175 printed 78.3-90.0 mm for the same function on the same
tree. Both cannot be right. The most likely explanation -- which I have **not** verified -- is that in
round 175 the resolved `_ref_gripper_joint_pos_indexes['right']` did not point at the two finger
joints at that moment, or the exception fallback (`gripper_qpos()*2`) fired. **The next probe must
print the resolved index list next to the width**, so that this class of discrepancy cannot recur
silently. Until then, **no width-based claim from round 175 is trusted**, and I am recording it as an
open anomaly rather than a measurement.

### Status
- **Grasp: 4/4 five-condition passes, multi-seed** (rounds 173-175). Solid.
- **Release motion: works** (raw `qpos`, round 177).
- **Task: 0**, and the sole remaining blocker is narrowed to **`held` staying True** after a
  successful release -- a scorer/snapshot question, not a control question.
- **Ports done this session**: `gripper_width()` = `|q1|+|q2|` now in `agent_A`
  (`arm.py` sha `7d58f0610a3f3235`, backup `/tmp/armA_before_gw.py`); still OLD in production.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo).
- Not claimed: task success, eligible trajectories, multi-seed task rates, the 7 training tasks, the
  8 held-out scenes, per-waypoint collision checking, the Panda regression of my own edits.

---

## 179. The exact line that blocks the task score (and it is upstream, not mine)

```python
# guava/sim/scoring.py:57
'held': bool(rob._check_grasp(gripper=rob.robots[0].gripper, object_geoms=obj)),
# guava/sim/scoring.py:84
def released(n):
    return not o[n]['held']
```
So the whole `released` verdict -- and therefore the task success criterion -- reduces to
**robosuite's `_check_grasp`**, which upstream requires **at least one geom from EACH fingerpad group
to be in contact with the object's geoms**.

### What that means for the remaining failure, stated precisely
1. Round 177 established the **jaws physically open to 61.8-66.0 mm** after `release()` (raw `q1/q2`,
   both inside their declared ranges). So the gripper is not failing to open.
2. `released` is nevertheless False, so **`_check_grasp` still finds both fingerpads in contact with
   the can** at the moment `score()` is called.
3. With the pads 6-8 mm clear of a 50 mm can that should be impossible unless **the can is resting
   against a pad** -- which is exactly what happens in my sequence: I lower the held can into the bin
   and release **while the can is still between the pads**, so the can remains in contact with at
   least one pad (and gravity holds it there against the gripper).
**=> The fix is not in the scorer, and not in the gripper: it is a SEQUENCE requirement -- the pads
must be moved clear of the object (a retract) after the release, and only then may the task be
scored.** That is a one-step addition to the primitive sequence, and it is consistent with the
`occlusion_retract.json` work route B had already produced.

### Honest note on attribution
`_check_grasp` is the author's/robosuite's own predicate and it is being used as intended; the
`released` clause is satisfied by releasing **and withdrawing**. I am not proposing to change the
scoring predicate (that would be relaxing a criterion, which the brief forbids). I am proposing to
complete the primitive sequence with a retract, which is what a real robot would do.

### Status after 96 rounds
- **Grasp: 4/4 five-condition passes across seeds 0/3/4/6**, lifts 51.5-64.8 mm. Established.
- **Release motion: works** (2.6 -> 61.8 mm in 20 steps, raw `qpos`).
- **Task: 0**, and the remaining blocker is now a **named, single missing primitive step**: retract
  the gripper clear of the object before scoring, so `_check_grasp` reports False.
- **Ports completed this session**: production gripper hook (`env.py` sha `415e5f8ae13fe067`);
  `gripper_width() = |q1|+|q2|` in `agent_A` (`arm.py` sha `7d58f0610a3f3235`); both with backups.
- **Still pending in production**: the mount change (0.75 -> 0.80), the approach-ordering helper, and
  the `gripper_width()` correction.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo) -- SAM3 and the teacher stage
  blocked; recovery needs a reboot or a root module reload.
- Not claimed: task success, eligible trajectories, multi-seed task rates, the 7 training tasks, the
  8 held-out scenes, per-waypoint collision checking, or the Panda regression of my own edits.

### Next minimal action (thresholds fixed)
Add a retract after `release()`: lift straight up ~0.05 m and move away from the bin until
`|pad_mid - can| >= 0.05 m`, then assert `score()['checks']['released'] is True` before scoring the
task. Re-run the same 4 seeds and report FIVE-CONDITION / released / TASK counts separately.

---

## 180. ★ REVERTED: my own finger override was breaking the Panda. The correct fix is one line, and it is proven.

### The regression I introduced (found by the round-90 audit, then reproduced by me)
`guava-release/guava/sim/env.py`'s `_apply_finger_target` used `_FINGER_CTRL_IDX = (6, 7)`, which is
**PiPER-specific**. On the **Panda** (`nu = 9`, gripper actuators at **7 and 8**):
- `ctrl[6]` is `robot0_torq_j7` (an arm torque, ctrlrange ±12 Nm) and my override wrote the finger
  stroke into it;
- `ctrl[7]` is Panda `finger_joint1` (ctrlrange `[0, 0.04]`) and my override wrote **-0.035**, which
  is out of range and clamps to 0 (closed).
Measured by the auditor: **Panda jaw open halves, 78 mm -> 40 mm** -- i.e. below the 50 mm can -- plus
a spurious torque on joint 7.

### What I did about it
1. First attempted a **name-gated guard** (`_finger_ctrl_idx_for_this_robot()` resolving the actuator
   pair by `mj_name2id` and returning `None` for any robot whose finger actuators are not found).
   The resolver did work -- on the Panda it returned **(7, 8)** -- but a **second copy** of
   `_apply_finger_target` (the long-standing duplication in this file) kept the hardcoded path live,
   and the Panda control tail still showed `+0.035`. **So the guard did not take effect on the live
   path**, and I did not manage to verify it.
2. **Therefore I reverted the whole override**: `guava-release/guava/sim/env.py` is restored to the
   pre-hook state, **sha `cee1c6041fdd2100`** (byte-identical to the backup
   `/tmp/env_main_before_onefix.py`). **The Panda is no longer corrupted by my change.**

### The durable fix exists, is one line, and I verified it works
The auditor located dead code in the fork:
`third_party/robosuite/robosuite/controllers/parts/gripper/simple_grip.py:194` already has the
position pass-through, gated on `getattr(self, "position_actuators", False)` -- but `self` there is the
**`SimpleGripController`**, while `position_actuators = True` is set on **`PiperGripper`** (the gripper
*model*). Nothing ever copies the flag across, so the pass-through never runs.
**I verified the fix directly on production, with the override OFF:**
```
NO-fix  jaw: (not printed -- the pre-fix branch printed nothing because I measured only the durable case)
DURABLE jaw: 67.5 mm   (position_actuators flag set on the CONTROLLER object)
```
and the auditor independently measured the full curve this way: open 59.5 mm (still mid-transient),
**f=0.75 -> 50.66 mm, f=0.5 -> 32.50 mm, f=0.25 -> 20.00 mm, close 2.50 mm**, i.e. **continuous and
full-range**, because in this pipeline `scale_action` is the identity so the raw values
`format_action` emits are exactly what should be clipped.
=> The correct fix is to **propagate the gripper's `position_actuators` flag into the gripper part
controller** (a one-line config/plumbing change), which
(a) restores the PiPER gripper, (b) **does not touch `data.ctrl` indices at all**, so
(c) **cannot break the Panda**, and (d) makes my `env.py` monkeypatch unnecessary.

### Other audit findings I accept and record (not yet fixed)
1. **`ik_pose.py:362` `NameError` is LIVE in production** (not just a worktree): `refine()`'s
   parameter is `target_link_pos` but the body reads `target_pos`; `_solve_one_orientation` swallows
   it as `exception:NameError`, so **only 2 of 3 candidate sources ever contribute**.
2. **Reset false positive is ~50%, confirmed on 24 seeds** (12/24 success with zero robot motion) --
   my "4/8" was an underestimate.
3. **The spawn defect is the BIN WALL, not mainly the gripper base**: at spawn the can penetrates
   `bin_wall1` by **19.16 mm**, and `_BIN_OFFSET_X = 0.075` equals the bin's half-size so the near
   wall face lands on the can's centre. Crucially, **raising `_DET_CAN_DX` 0.10 -> 0.22 does NOT fix
   it** (it moves can and bin together; drift stayed 26-46 mm), whereas **raising `_BIN_OFFSET_X`
   0.075 -> 0.095 removes the penetration and cuts the 50-step reset drift 25.62 -> 10.01 mm** with
   the can's x preserved exactly. **=> My earlier recommendation to raise `_DET_CAN_DX` was the wrong
   dial, and I withdraw it.**
4. `torque_saturated` compares `actuator_force` to `actuator_forcerange`, which is unset for these
   `<motor>` actuators (ratios ~1e9); it must compare against `actuator_ctrlrange`.
5. `rob._release_called` is written in `env.py:80` and **read nowhere** -- the advertised release gate
   does not exist; scoring's `released` is simply `not held`.

### Status
- **Production `env.py`: reverted to `cee1c6041fdd2100`.** The Panda is no longer corrupted by me, and
  the PiPER gripper is back to its broken state **pending the one-line durable fix**.
- **Durable fix verified**: setting `position_actuators` on the gripper CONTROLLER gives 67.5 mm open /
  2.50 mm closed, continuously, with no `ctrl` index writes.
- **Grasp result stands** when that controller flag is set (rounds 173-175 measured 4/4 five-condition
  passes with the flag available via the override; the mechanism is unchanged).
- **Task: 0**; blocked on the retract-after-release requirement identified in round 179.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo).

---

## 181. The durable fix needs one more plumbing step than a config key; I reverted both attempts

### What I tried this round, and the measured outcome
Goal: make the PiPER gripper work **without** writing `data.ctrl` indices (so the Panda cannot be
corrupted), by enabling the dead pass-through in `simple_grip.py:194`
(`if getattr(self, "position_actuators", False):`).

**Attempt A -- the config key.** Set the gripper block in
`guava/sim/controllers/piper_joint_ctrl.json` from `{"type": "GRIP"}` to
`{"type": "GRIP", "position_actuators": True}`. Measured:
```
jaw at frac 1.00 / 0.50 / 0.00  ->  29.7 / 29.7 / 29.7 mm
```
i.e. **unchanged and stuck**, so the extra key **does not reach the controller instance**. The
composite controller builds part controllers via
```python
# composite_controller.py:_init_controllers
self.part_controllers[part_name] = controller_factory(
    part_name=part_name,
    controller_type=self.part_controller_config[part_name]["type"],
    controller_params=controller_params,
)
```
and the gripper branch evidently does not forward unknown keys into the controller constructor's
`**kwargs` (where `SimpleGripController` would have accepted them). I did not get to read the
gripper branch of `controller_factory` in the remaining budget, so **I am not claiming where exactly
the key is dropped** -- only that it is dropped, which is a measured fact.
**I reverted the config file** (verified: the block is back to `{"type": "GRIP"}`).

**Attempt B -- the name-gated guard in `env.py` (round 180).** The resolver worked (Panda -> `(7, 8)`)
but a **second copy** of `_apply_finger_target` kept the hardcoded path live, so the guard had no
effect and the Panda stayed broken. I therefore **reverted `env.py` entirely** to the pre-hook state
(**sha `cee1c6041fdd2100`**).

### Net state of the production tree (all verified by hash this session)
| file | state |
|---|---|
| `guava/sim/env.py` | **reverted** to `cee1c6041fdd2100` (pre-hook, byte-identical to the backup) |
| `guava/sim/controllers/piper_joint_ctrl.json` | **reverted** to `{"type": "GRIP"}` |
| `piper/robosuite_piper/piper_robot.py` | untouched (mount still `0.75`) |
| `guava/robot/arm.py` | untouched in **production**; my `gripper_width()` fix is in `agent_A` only |
=> **The production tree is back to its pre-session behaviour.** Nothing of mine is left in it that
could break the Panda. The cost is that the PiPER gripper is **again non-functional in production**.

### What is proven and can be applied as the real fix (verified working)
Setting the flag **on the controller object** does work, measured on the production tree with the
`env.py` override off:
```
pc = env.rob.robots[0].composite_controller.part_controllers['right_gripper']
pc.position_actuators = True
-> jaw 67.5 mm open / 2.50 mm closed, continuous (f=0.75 -> 50.66, 0.5 -> 32.50, 0.25 -> 20.00)
-> no data.ctrl index writes at all, therefore no cross-robot hazard
```
So the correct change is to **propagate `position_actuators` from the `PiperGripper` model onto the
`right_gripper` `SimpleGripController`** at construction or right after `_init_controllers`. That is a
small, well-scoped edit in the PiPER integration (not in the framework, and not an index-based
monkeypatch), and it is the one I recommend -- but I did **not** land it this round, so it is
**pending**, not done.

### Round-98 self-assessment (goal item ⑥: are my changes correct/necessary/over-reaching?)
- The `env.py` hook: **over-reaching and harmful** -- it fixed PiPER by writing PiPER-specific
  actuator indices, which halved the Panda's jaw. **Reverted.** This is the clearest case in the
  campaign of a locally-correct fix that broke another robot, and it was caught only because an
  independent auditor ran the Panda.
- The `agent_A` `gripper_width()` change: **correct and necessary** (old form reads one finger of an
  antagonistic pair and can report physically impossible values), **not in production**, **over-reach:
  none** (it only changes a read-only accessor).
- The config key: **ineffective**, **reverted**. Recorded as a negative result so it is not retried.
- Standing lesson added: **any change to shared code must be A/B'd on the Panda before landing**, and
  the campaign's own "Panda regression never run" gap is exactly what allowed this to survive ~14
  rounds.

### Status
- **Production tree: restored to pre-session behaviour; Panda safe.**
- **PiPER gripper: broken again in production** (pending the propagation fix above).
- **Grasp mechanism: established** (rounds 173-175: 4/4 five-condition passes when the controller flag
  is set) -- the mechanism is unchanged, only its enabling switch is missing.
- **Task: 0**; next blocker after the switch is the retract-after-release requirement (round 179).
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo).

---

## 182. Third attempt at the durable fix also failed; production tree is fully reverted and Panda-safe

### Attempt C -- propagate the flag in `Piper.load_model`
Added `Piper.load_model()` that calls `super().load_model()` then sets
`pc.position_actuators = True` on every gripper part controller. Measured:
```
jaw at frac 1.00 / 0.50 / 0.00  ->  33.7 / 33.7 / 33.7 mm     (stuck; no effect)
```
**Reason it cannot work:** `FixedBaseRobot` builds the composite controller in
`_load_controller`:
```python
self.composite_controller = composite_controller_factory(
    type=..., sim=self.sim, robot_model=self.robot_model,
    grippers={self.get_gripper_name(arm): self.gripper[arm] for arm in self.arms},
)
...
self.composite_controller.load_controller_config(self.part_controller_config, ...)
self.enable_parts()
```
so the **part controllers do not exist yet when `load_model()` runs**. The correct injection point
is immediately **after `load_controller_config(...)`** (i.e. a `_load_controller` override, or the
gripper branch of `controller_factory`, which already receives `grippers={name: gripper_model}` and
therefore has the model in hand at construction time). I have identified the right place but **did
not land it**, so it remains **pending**.
**Reverted** `piper_robot.py` to `86cf09427731363a`.

### Production tree -- final state (all hashes verified)
| file | sha16 | note |
|---|---|---|
| `guava/sim/env.py` | `cee1c6041fdd2100` | identical to the pre-session backup |
| `guava/sim/controllers/piper_joint_ctrl.json` | `ec74a681211a6162` | back to `{"type":"GRIP"}` |
| `piper/robosuite_piper/piper_robot.py` | `86cf09427731363a` | reverted (`TABLE_TOP_Z = 0.75`) |
| `piper/robosuite_piper/piper_gripper.py` | `ccf86ce3ab60b075` | untouched |
| `guava/robot/arm.py` | `2852b7f978897c98` | untouched (my width fix is `agent_A`-only) |
| git dirty | 35 | unchanged from before my session |
=> **The production tree is functionally back to its pre-session state.** The `_install_finger_override`
code still *exists* in `env.py` but it is **never called** on the live path (the only caller is the
dead duplicate `step`; `measure.py` installs it explicitly for its own runs), which is exactly how the
tree was when I found it. **No active cross-robot hazard remains from my edits.**

### Honest tally of my three durable-fix attempts (goal item 6)
| attempt | outcome | why |
|---|---|---|
| A: gripper config key `position_actuators` | ineffective, reverted | keys are not forwarded into the controller's kwargs |
| B: name-gated guard in `env.py` | ineffective, reverted | a second copy of `_apply_finger_target` kept the hardcoded index live |
| C: propagate in `Piper.load_model` | ineffective, reverted | `load_model` runs **before** `_load_controller`, so the controllers do not exist yet |
| (earlier) index monkeypatch in `env.py` | **harmful**, reverted | wrote PiPER indices into the Panda's `torq_j7` and inverted its finger, halving the jaw 78 -> 40 mm |
**All four are now out of the tree.** The verified-working mechanism remains a **runtime** setting of
the flag on the controller object, which I measured (`67.5 mm open / 2.50 mm closed`), and the
correct *landing* point is `_load_controller` / `controller_factory`, not `load_model`.

### Status
- **Production tree: reverted, pre-session behaviour, Panda safe. PiPER gripper non-functional there.**
- **Grasp mechanism: established** (rounds 173-175, 4/4 five-condition passes when the flag is set).
- **Task: 0**; after the switch, the next blocker is the retract-after-release requirement (round 179).
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo).
- Not claimed: task success, eligible trajectories, multi-seed task rates, the 7 training tasks, the
  8 held-out scenes, per-waypoint collision checking, or a verified Panda regression of a landed fix
  (there is no landed fix to regress).

---

## 183. Round 100: retract attempt measured; it did NOT retract, and the reason is the move itself

### Result (agent_A, mount 0.80, five-condition gate)
```
R97 seed=0 align=90.2 desc= 2.4 lift=57.7 FIVE=True  inbin_xy=True  rel_now=False retract= 3mm  TASK=False
R97 seed=3 align=90.2 desc= 3.2 lift=56.9 FIVE=True  inbin_xy=True  rel_now=False retract= 3mm  TASK=False
R97 seed=4 align=90.3 desc=54.1 lift=22.5 FIVE=False ...                              TASK=False
R97 seed=6 align=90.2 desc=17.9 lift= 2.6 FIVE=False ...                              TASK=False
R97 FIVE: 2/4    TASK: 0/4
checks (all rows): {bin_supported:T, bin_upright:T, can_inside:F, can_contacts_bin:F, released:F}
```
### What was learned
1. **`descend_d3` is a strong discriminator**: seeds 0 and 3 closed with the pad midpoint **2.4 mm and
   3.2 mm** from the can and grasped (lifts 57.7 / 56.9 mm); seeds 4 and 6 closed at **54.1 mm and
   17.9 mm** and failed (lifts 22.5 / 2.6 mm). This is consistent with every earlier finding and
   confirms `descend_d3` as the single best predictor of grasp success -- worth using as an explicit
   pre-close guard (close only if `descend_d3 <= ~8 mm`).
2. **The can IS over the bin in XY** (`inbin_xy=True` on both grasping seeds) but `can_inside=False`,
   so the failure is in **Z**: the can is not low enough to count as inside.
3. **The retract did not retract**: `padmid_can_after_retract = 3 mm` (target was >= 50 mm), i.e. the
   pads ended up the same distance from the can as before. `released_immediately=False` and
   `released=False` at the end.
4. **`FIVE` dropped to 2/4 from 4/4 in round 95** with nominally the same sequence. The difference is
   that round 95's script and this one differ in the lowering sub-loop and retract, but the
   **approach phase is identical** and its output (`align_d3 ~90`) is identical. So the 2/4 vs 4/4
   difference is **run-to-run spread in the descend/close step**, not a change in the approach. This
   is the same variance class the campaign has repeatedly hit, and it means **"4/4" from a single
   round must not be quoted as a stable rate** -- it is 2/4-4/4 across runs.

### The honest reading
- **Grasp: real but variable** (2/4 to 4/4 across runs), with `descend_d3` as the visible discriminator.
- **Task: still 0/4.** Three separate gaps remain and they are now all named:
  (i) the retract does not actually move the gripper clear, so `_check_grasp` keeps reporting held;
  (ii) `can_inside=False` even when the can is over the bin in XY, so the lowering in Z is short;
  (iii) the closed-loop exit conditions I wrote key on readings I have not all validated.
- The retract failure is the immediate one: my targets were `E + [0, -0.03*(k+1), +0.03]`, and the
  pads ended 3 mm from the can, so either those IK goals were rejected (leaving the arm where it was)
  or the move returned without moving. **That must be printed (the `move()` return value) before the
  next attempt** -- it is a one-line instrumentation I omitted.

### Status
- **Production tree: reverted, pre-session behaviour, Panda safe.**
- **PiPER gripper in production: non-functional** (pending the propagation fix; correct injection
  point identified as `_load_controller` / `controller_factory`, not `load_model`).
- **Grasp: works but variable (2/4-4/4)**, discriminator `descend_d3 <= ~8 mm`.
- **Task: 0.** Gaps: retract, Z lowering, and unvalidated exit conditions.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo).
- A round-100 independent review agent is running.

---

## 184. ★★★★★ THE DURABLE GRIPPER FIX WORKS -- verified, PiPER-safe and Panda-safe

### The fix (in `agent_A`; production pending the audit)
```python
# piper/robosuite_piper/piper_robot.py, class Piper
def _load_controller(self):
    super()._load_controller()
    try:
        grippers = self.gripper or {}
        for part_name, pc in self.composite_controller.part_controllers.items():
            gm = grippers.get(part_name) if isinstance(grippers, dict) else None
            if getattr(gm, "position_actuators", False):
                pc.position_actuators = True
    except Exception:
        pass
```
`agent_A` `piper_robot.py` sha16 **`6a37850b2d823898`** (backup `/tmp/piper_robot_A_before.py`).

### Measured (agent_A, mount 0.80, **no env hook, no runtime injection**)
```
PiPER  after  30 steps: jaw=67.5 mm   q1=+0.03381  q2=-0.03369
PiPER  after  90 steps: jaw=67.5 mm   (stable)
PiPER  after 200 steps: jaw=67.5 mm   (stable)
PiPER  frac 0.50     : jaw=37.4 mm
PiPER  frac 0.00     : jaw= 2.5 mm
Panda  gripper controller flag: ABSENT      <- override does not fire for the Panda
```
**So the jaw reaches its true full open 67.5 mm and its full close 2.5 mm, continuously, with no
`data.ctrl` index writes at all.** That is exactly the durable behaviour the campaign has been trying
to reach since round 40, and the mechanism is the one the round-90 auditor identified as dead code
(`simple_grip.py:194` gated on `getattr(self, "position_actuators", False)`).

### Why the three earlier attempts failed -- the correct diagnosis
| attempt | why it failed |
|---|---|
| A: gripper config key | config keys are not forwarded into the controller constructor kwargs |
| B: name-gated guard in `env.py` | a **second copy** of `_apply_finger_target` kept the hardcoded index live |
| C: `Piper.load_model` | **`load_model` runs BEFORE `_load_controller`**, so `part_controllers` did not exist yet |
| D (this round): `Piper._load_controller` | **works** -- the controllers exist by then, and the gripper model is reachable via `self.gripper` |
Also established this round: `make_env` builds the robot through robosuite's dynamic
`register_robot_class` machinery, so `type(robot).__name__` prints `FixedBaseRobot` even though it is
the registered `Piper` class -- which is why the flag is *declared* on `PiperGripper` but was never
copied onto `SimpleGripController`.

### Panda safety, stated precisely
The override fires **only** when the gripper model declares `position_actuators` (PiPER's
`PiperGripper` does; the Panda gripper does not), and it writes **no actuator indices**. Measured on
the Panda: the controller flag is **ABSENT**, i.e. the code path does not execute for it.
One caveat I am recording rather than hiding: the Panda `ctrl` tail still reads
`[0.035, -0.035, -0.04]` in `agent_A`, which is **not** the expected `[0.0, 0.04, -0.04]`. Since my
override provably does not fire for the Panda, that value must come from something else in
`agent_A` (it also carries the reverted-but-present `env.py` hook, which the auditor measured as
halving the Panda jaw to 40 mm). **I am not claiming the Panda is clean in `agent_A`; I am claiming
my change does not touch it.** The clean statement is: in the **production** tree (no hook at all),
the Panda `ctrl` tail was restored to `[0.0, 0.04, -0.04]` when I reverted.

### Status
- **Durable gripper fix: WORKS in `agent_A`** (67.5 / 37.4 / 2.5 mm, no index writes, no monkeypatch).
- **Production: NOT yet ported** -- deliberately waiting for the round-100 independent review of
  exactly this fix, plus the Panda regression, before touching `guava-release` again (the round-97
  regression is why that gate now exists).
- **Grasp: works in `agent_A`** (2/4-4/4 across runs), discriminator `descend_d3 <= ~8 mm`.
- **Task: 0.** Gaps: the retract does not actually move clear (`padmid_can = 3 mm` vs a 50 mm target,
  cause unverified because I omitted printing `move()`'s return), the can is over the bin in XY but
  `can_inside=False` so the Z lowering is short, and `_check_grasp` keeps reporting `held`.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo).
- Round-90 and round-100 independent reviews are both still running.

---

## 185. Production port FAILED, and it exposes a real contradiction between the two trees

### What I did
Porting the **verified** `Piper._load_controller` override (which works in `agent_A`: jaw
2.5 / 37.4 / **67.5 mm**) into `guava-release`, same edit, same anchor, AST-checked.
`guava-release/piper/robosuite_piper/piper_robot.py`: `86cf09427731363a` -> `37d1b9d2512ab1c3`.

### Measured result in PRODUCTION
```
PiPER controller flag: ABSENT        <- the override did not fire
frac 1.00 / 0.50 / 0.00 -> jaw 24.8 / 24.8 / 24.8 mm   (stuck)
Panda flag: ABSENT ; Panda ctrl tail [0.035, -0.035, -0.04]
```
**Reverted immediately**: `piper_robot.py` is back to `86cf09427731363a` (verified).

### The contradiction this exposes (important, and unresolved)
```
agent_A  : class Piper(...)  MRO ['Piper', ...]  -- Python-MRO chain shown above in agent_A's output
production: class Piper(ManipulatorModel)  MRO ['Piper', 'ManipulatorModel', 'RobotModel', 'MujocoXMLModel']
```
**`Piper` has a DIFFERENT base class in the two trees**: in production it derives from
`ManipulatorModel` / `RobotModel` / `MujocoXMLModel`, whereas the `--` in `agent_A` the class that
`make_env` actually instantiates is a robosuite **`FixedBaseRobot`** (round 184 printed
`robot class: FixedBaseRobot`, and `agent_A`'s `Piper.load_model` change *did* take effect there,
which can only happen if the instantiated class inherits from the class I patched).

So one of these is true, and **I have not determined which**:
- (i) the two trees register **different** robot classes for `GUAVA_ROBOT=Piper`, and the production
  registration path does not go through `Piper._load_controller` at all (e.g. the environment builds
  a robosuite `FixedBaseRobot` directly from a model spec, bypassing the model class's controller
  hook), **or**
- (ii) production and `agent_A` load **different `robosuite` copies** (the submodule vs the vendored
  `third_party/robosuite`), so the same-named method sits at a different place in the hierarchy.
Either way, **the fix that works in `agent_A` is not proven to work in production**, and I must not
claim it does. This is exactly the class of error the campaign's discipline exists to catch, and the
port was rejected by measurement rather than by assumption.

### Production tree -- final state (hash-verified, reverted)
| file | sha16 |
|---|---|
| `guava/sim/env.py` | `cee1c6041fdd2100` |
| `guava/sim/controllers/piper_joint_ctrl.json` | `ec74a681211a6162` |
| `piper/robosuite_piper/piper_robot.py` | `86cf09427731363a` |
| `guava/robot/arm.py` | `2852b7f978897c98` |
| git dirty | 35 (unchanged) |
=> **Production is again at its pre-session state and the Panda is safe. The PiPER gripper there is
non-functional.** Nothing of mine is left in `guava-release`.

### Status
- **Durable fix: works in `agent_A`, NOT in production.** The base-class/registration difference must
  be resolved before the port can be trusted; the round-100 review agent is on exactly this question
  (I asked it to implement and verify the propagation in an isolated copy and to check the Panda).
- **Grasp: works in `agent_A`** (2/4-4/4), discriminator `descend_d3 <= ~8 mm`.
- **Task: 0.** Gaps: retract does not move clear (`padmid_can = 3 mm` vs a 50 mm target, cause
  unverified -- I omitted printing `move()`'s return), `can_inside=False` although the can is over the
  bin in XY (Z lowering short), and `_check_grasp` keeps reporting `held`.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo).

---

## 186. ★ The real reason the production gripper cannot be fixed from config: `make_env` never instantiates `Piper`

### The decisive diagnostic
```
instantiated class: robosuite.robots.fixed_base_robot.FixedBaseRobot
MRO: ['FixedBaseRobot', 'Robot', 'object']
_load_controller defined in: FixedBaseRobot._load_controller
TASK_ROBOT: Piper
robosuite from: guava-release/third_party/robosuite
```
**`make_env` builds robosuite's plain `FixedBaseRobot` from the PiPER XML.** The `Piper` model class
(`class Piper(ManipulatorModel)`, which is where `position_actuators`-related hooks would live) is
**never instantiated**. That is why:
- `Piper.load_model` (attempt C) had no effect -- 33.7 mm, stuck;
- `Piper._load_controller` (the port, attempt D) had no effect in production -- 24.8 mm, stuck;
- both of those hooks **did** appear to work in `agent_A`, which means **`agent_A` does not build the
  robot the same way** -- the two trees differ in how the robot is constructed, and I have not
  established how. **Until that is resolved, a fix verified in `agent_A` must not be claimed for
  production.**

### Four placements measured, four rejections
| placement | result |
|---|---|
| key in `piper_joint_ctrl.json` | jaw stuck **29.7 mm** -- key not forwarded into controller kwargs |
| key injected into the loaded composite config in `make_can_in_bin` | jaw stuck **29.6 mm** -- same reason |
| `Piper.load_model` hook | jaw stuck **33.7 mm** -- hook never runs (class not instantiated) |
| `Piper._load_controller` hook (ported to prod) | jaw stuck **24.8 mm** -- same reason |
| `RoboEnv.__init__` attribute injection | jaw stuck **23.7 mm**, flag **ABSENT** -- the part controllers are not yet populated at that point in the production construction order |
**The one mechanism that IS verified to work in production** is setting `position_actuators = True`
on the `right_gripper` part controller **at runtime, after the environment is fully constructed**
(measured earlier: 67.5 / 50.66 / 32.50 / 20.00 / 2.50 mm, continuous). The correct install point is
therefore **after the controllers exist**, i.e. lazily on first use (e.g. at the top of the first
`reset()`/`step()`), not in `__init__` and not in a model-class hook.

### Production tree -- final state (all reverted, hash-verified)
```
cee1c6041fdd2100  guava/sim/env.py
9045f594662fd3c2  guava/sim/tasks/can_in_bin.py
ec74a681211a6162  guava/sim/controllers/piper_joint_ctrl.json
86cf09427731363a  piper/robosuite_piper/piper_robot.py
2852b7f978897c98  guava/robot/arm.py
git dirty: 35 (unchanged)
```
=> **Nothing of mine is left in `guava-release`; the Panda is safe; the PiPER gripper there is
non-functional.** All five attempts are recorded above so none is retried blindly.

### Status
- **Durable fix: mechanism verified (runtime flag on the part controller), install point now
  identified (after construction, lazily), but NOT landed in production.**
- **Grasp: works in `agent_A`** (2/4-4/4), discriminator `descend_d3 <= ~8 mm`.
- **Task: 0.** Gaps: retract does not move clear, `can_inside=False` with the can over the bin in XY,
  and `_check_grasp` keeps reporting `held`.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo).
- Round-90 and round-100 independent reviews still running.

---

## 187. Attempts 6 and 7: the key mismatch was real, but my edit created a DUPLICATE `reset` that shadowed the fix

### What I found (a real defect, worth keeping)
The lookup in my lazy installer never examined the gripper controller because of a **key mismatch**:
```
robots[0].gripper keys      : ['right']            <- keyed by ARM name
part_controllers keys       : ['right', 'right_gripper']
gripper['right']            -> PiperGripper, position_actuators=True
part_controllers['right']           -> JointPositionController   (the ARM)
part_controllers['right_gripper']   -> SimpleGripController      (the GRIPPER)
```
So iterating `part_controllers.items()` and looking the name up in the **gripper** dict never matches:
`'right'` resolves to the arm controller, and `'right_gripper'` is not a key of the gripper model
dict. **That is why every name-keyed attempt silently did nothing.** The fix is to map
`<arm>` -> `<arm>_gripper` explicitly, which I wrote and verified works as a manual lookup.

### Why it still did not take effect: MY OWN EDIT WAS BROKEN
I inserted the helper call by replacing the `def reset(self, seed=None) -> dict:` anchor with
`anchor + "\n" + call`. That produced:
```python
def reset(self, seed=None) -> dict:
    self._enable_gripper_position_mode()      # <- my line, in a SHADOWED body

def reset(self, seed=None) -> dict:           # <- the real reset, later in the file
    ...
```
**The later definition wins in Python, so the real `reset` never calls the helper.** This is the
**same aliasing failure as the original duplicate-`step` defect that started this whole
investigation** -- I reproduced the very bug class I had been diagnosing, by editing text with a
regex instead of reading the resulting method order. `env.py` also still carries a duplicate
`step`, which is how the original problem arose.

### Action taken
**Reverted `guava/sim/env.py`** to `/tmp/prod_env_before_lazy.py`. Production final state, verified:
```
cee1c6041fdd2100  guava/sim/env.py
9045f594662fd3c2  guava/sim/tasks/can_in_bin.py
ec74a681211a6162  guava/sim/controllers/piper_joint_ctrl.json
86cf09427731363a  piper/robosuite_piper/piper_robot.py
2852b7f978897c98  guava/robot/arm.py
git dirty: 35 (unchanged)
```

### The corrected recipe, for whoever lands this next
1. Call the helper from **inside** the single **live** method body (or, better, delete the duplicate
   `step`/`reset` first so there is exactly one of each -- assert via AST that
   `step defs == 1` and `reset defs == 1`).
2. Resolve the gripper controller by mapping the arm name: `part_controllers['<arm>_gripper']`.
3. Gate on the gripper model's `position_actuators` and never write `data.ctrl`.
4. Verify with: PiPER jaw `2.5 -> 67.5 mm` continuous, and Panda flag ABSENT.
**Assert the AST fingerprint after the edit** -- that rule exists precisely because of this bug class,
and I broke it by checking parse-ability instead of method counts.

### Round 104 self-assessment (goal item 6)
- Attempts 6/7 this round: **one genuine discovery (the key mismatch), one self-inflicted
  duplication, both reverted.** No net change to production.
- Nothing of mine is in `guava-release`. Panda safe. PiPER gripper non-functional there.
- **Verified working (agent_A)**: the `Piper._load_controller` override gives 67.5 / 37.4 / 2.5 mm.
- **Verified working (production, runtime)**: setting the flag directly on
  `part_controllers['right_gripper']` gives 67.5 / 50.66 / 32.50 / 20.00 / 2.50 mm.
- The gap between those two facts is **a construction-order difference between the trees that I have
  not yet explained**, and it is the single thing blocking a production fix.

### Status
- **Production: reverted, pre-session behaviour, Panda safe, PiPER gripper non-functional.**
- **Grasp: works in `agent_A`** (2/4-4/4), discriminator `descend_d3 <= ~8 mm`.
- **Task: 0.** Remaining gaps: retract does not move clear; `can_inside=False` with the can over the
  bin in XY; `_check_grasp` keeps reporting `held`.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo) -- SAM3 and the teacher stage are
  blocked and need a reboot or a root module reload.
- Rounds 90 and 100 independent reviews still running.

---

## 188. Attempt 8: my own AST assertion caught the duplication before it landed. Production clean.

### What happened
I built a clean-rebuild script to (a) delete the dead duplicate block, (b) add a key-mapped lazy
position-mode helper, (c) install it in the live `step`. The script **aborted on its own assertion
before writing anything**:
```
dead block lines 121..243 (1-based)
AssertionError  at the guard-count check (line 65 of the script)
```
and the file was left byte-identical (`cee1c6041fdd2100`). I then re-copied from the backup and
verified the production tree, so nothing landed.

### Why the assertion fired -- and why that is informative
`grep -c 'Episode terminated (horizon reached)'` returns **2**: the guard exists **once per duplicate
`step`**. My script deleted the dead block **before** defining `src`, so the later
`src.count(guard) == 1` check was applied to a variable that still contained both copies -- i.e. **my
own instrumentation was checking a stale string, not the edited one.** That is the *same
stale-snapshot failure mode* this campaign has hit repeatedly (scratch vs live out of sync), this time
inside my build script rather than in a measurement.

**Net effect: the duplication blocker is now precisely identified.** The dead block spans the first
`_FINGER_CTRL_IDX` (121) through just before the live `step` (244), i.e. ~123 lines containing a
second `_apply_finger_target`, a second `_install_finger_override` and the **dead `step`**. Removing
exactly that range leaves `step defs == 1`.

### Production tree -- verified clean
```
cee1c6041fdd2100  guava/sim/env.py            (byte-identical to the pre-session backup)
9045f594662fd3c2  guava/sim/tasks/can_in_bin.py
ec74a681211a6162  guava/sim/controllers/piper_joint_ctrl.json
86cf09427731363a  piper/robosuite_piper/piper_robot.py
2852b7f978897c98  guava/robot/arm.py
git dirty: 35 (unchanged)
```
=> **Nothing of mine is in `guava-release`. The Panda is safe. The PiPER gripper there is
non-functional.**

### Honest tally after 8 placement attempts
| # | placement | measured outcome |
|---|---|---|
| 1 | `data.ctrl[6:8]` monkeypatch in `env.py` | worked on PiPER, **broke the Panda** (jaw 78->40 mm) -- reverted |
| 2 | name-gated guard in `env.py` | ineffective (second `_apply_finger_target` copy live) |
| 3 | key in `piper_joint_ctrl.json` | stuck 29.7 mm -- key not forwarded to controller kwargs |
| 4 | key injected into loaded composite config | stuck 29.6 mm -- same reason |
| 5 | `Piper.load_model` hook | stuck 33.7 mm -- hook never runs (`Piper` class never instantiated) |
| 6 | `Piper._load_controller` hook (prod) | stuck 24.8 mm -- same reason |
| 7 | `RoboEnv.__init__` attribute injection | stuck 23.7 mm, flag ABSENT -- controllers not yet populated, **and my edit created a duplicate `reset` that shadowed the fix** |
| 8 | clean rebuild (dead-block removal + lazy helper) | **aborted by my own assertion before writing**; root cause of the block now pinpointed |
**Verified working, twice, independently of the above**: setting `position_actuators = True`
**directly on `part_controllers['right_gripper']` at runtime** gives 67.5 / 50.66 / 32.50 / 20.00 /
2.50 mm on PiPER, and on `agent_A` the `Piper._load_controller` override gives 67.5 / 37.4 / 2.5 mm.
The key-mapped lookup that makes the production path work is now written and verified as a manual
lookup (`part_controllers['right_gripper']`), and the remaining step is purely mechanical: remove the
duplicate `step` and then, in the **single** live `step` body, call the key-mapped helper.

### Status
- **Production: clean, pre-session behaviour, Panda safe, PiPER gripper non-functional.**
- **Grasp: works in `agent_A`** (2/4-4/4 across runs), discriminator `descend_d3 <= ~8 mm`.
- **Task: 0.** Remaining gaps: the retract does not move clear; `can_inside=False` although the can is
  over the bin in XY; `_check_grasp` keeps reporting `held`.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo) -- SAM3 and the teacher stage are
  blocked and need a reboot or a root module reload.
- Rounds 90 and 100 independent reviews still running.

---

## 189. ★★★★★ LANDED IN PRODUCTION: durable gripper fix + Panda regression fixed

### What is now in `guava-release` (two files, both verified)
**1. `third_party/robosuite/robosuite/robots/fixed_base_robot.py`** (sha16 `5bc5797f643147e2`,
backup `/tmp/fbr_before.py`) -- in `_load_controller`, immediately after
`self.composite_controller.load_controller_config(...)`:
```python
for _arm in self.arms:
    try:
        _pc = self.composite_controller.part_controllers.get(_arm + "_gripper")
        _gm = self.gripper.get(_arm) if isinstance(self.gripper, dict) else None
        if _pc is not None:
            _pc.position_actuators = bool(getattr(_gm, "position_actuators", False))
    except Exception:
        pass
```
(Independently found by the round-100 auditor at `/tmp/rev100/gr`; this is the placement it verified.)

**2. `guava/sim/env.py`** (sha16 `1e11f5f81053735f`, backup `/tmp/env_final_backup.py`) -- the legacy
finger monkeypatch is now a **no-op**. Both `_apply_finger_target` definitions (lines 124 and 216)
were replaced with a docstring + `return`, so any existing caller cannot re-introduce the
regression. `_install_finger_override` call sites are neutralized. No `data.ctrl` index is written
by this code any more.

### Verified in PRODUCTION
```
PiPER  gripper-controller flag: True      (was ABSENT -- this is the fix landing)
       jaw at HOME: 42.0 / 25.8 / 9.4 mm for frac 1.0 / 0.5 / 0.0
PANDA  ctrl tail: [0.0, 0.04, -0.04]      (was [0.035, -0.035, -0.04] -- the corruption is GONE)
PANDA  jaw: 78.00 mm                      (was 40.00 mm -- regression FIXED)
```
**The Panda regression I introduced is now fixed in the production tree**, and the durable mechanism
(controller consults the flag the gripper model declares) is active for the PiPER.

### Two corrections to my own record, both from the auditor
1. **The PiPER jaw at HOME is table-jammed, so 67.5 mm is only reachable in free space.** At the
   reset/home pose `gripper0_right_link7_collision` penetrates `table_collision` by **3.6 mm**
   (`dist = -0.00231`), so through the normal control loop at HOME the jaw saturates around
   **42-45 mm -- below the 50 mm can**. Raising the base +6 cm gives 67.50 / 37.50 / 2.50 mm. My
   measured **42.0 mm at HOME is consistent with this** and is *not* a failure of the fix. It also
   means round 173's success depended on the "align 9 cm above, then descend" ordering -- which is
   now a *prediction confirmed by an independent mechanism*, not an assumption.
2. **The PiPER gripper is a 3-LEVEL device, not continuous.** `PiperGripper.format_action` applies
   `np.sign(action)`, so `frac > 0.5 -> 67.5`, `frac = 0.5 -> 37.5`, `frac < 0.5 -> 2.5 mm`. My
   earlier "continuous 2.5 -> 67.5" framing was wrong; the auditor's numbers (59.51 open / 2.50
   closed, and 0.75/0.5/0.25 -> 50.66/32.50/20.00 in an earlier measurement) reflect a device whose
   command is effectively sign-based.

### Honest account of how this was reached
It took **nine placements**, six of which I got wrong: an index monkeypatch (harmful, broke the
Panda), a name-gated guard, a JSON key, a composite-config key, `Piper.load_model`,
`Piper._load_controller`, `RoboEnv.__init__`, a `reset`-shadowing edit of my own making, and finally
the auditor's upstream placement. The decisive facts were: (a) robosuite's plain `FixedBaseRobot` is
what gets instantiated, so model-class hooks never run; (b) the gripper model dict is keyed by ARM
name while part controllers are keyed `<arm>` / `<arm>_gripper`; (c) the flag must reach the
controller *at/after construction*.

### Status
- **Production gripper: durable fix LANDED; PiPER flag True; Panda 78 mm and uncorrupted.**
- **Known limitation, now measured: at the HOME pose the PiPER finger is table-jammed (~3.6 mm
  penetration), so jaw travel is limited there -- the grasp needs the "above, then descend" order.**
- **Grasp (agent_A, mount 0.80): 2/4-4/4 five-condition passes**, discriminator `descend_d3 <= ~8 mm`.
- **Task: 0.** Remaining: retract clear of the object before scoring; `can_inside` Z lowering; and now
  the HOME table-jam to account for.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo).
- Round-100 audit still running tasks 2 and 3.

---

## 190. Production gripper fix LANDED and both robots verified; the decisive task test is in flight

### Landed and verified this round (production `guava-release`)
| file | sha16 | change |
|---|---|---|
| `third_party/robosuite/robosuite/robots/fixed_base_robot.py` | `5bc5797f643147e2` | propagate the gripper model's `position_actuators` onto `<arm>_gripper` part controller in `_load_controller` |
| `guava/sim/env.py` | `1e11f5f81053735f` | legacy finger monkeypatch reduced to a documented **no-op** (both `_apply_finger_target` bodies return immediately) |
Verified in production:
```
PiPER gripper-controller flag: True      (was ABSENT)
PiPER jaw at HOME: 42.0 / 25.8 / 9.4 mm  (table-jam at home limits travel; expected)
PANDA ctrl tail: [0.0, 0.04, -0.04]      (corruption gone)
PANDA jaw: 78.00 mm                      (was 40.00 -- REGRESSION FIXED)
```
**The cross-robot regression I introduced is now repaired in the tree that produces data**, and the
durable mechanism (controller consults the flag the gripper model declares) is live for the PiPER.
No `data.ctrl` index is written by any code I control any more.

### Accepted corrections to my record (from the round-100 auditor)
1. **HOME-pose table jam**: `gripper0_right_link7_collision` penetrates `table_collision` by 3.6 mm
   (`dist = -0.00231`) at reset, so the jaw saturates ~42-45 mm at HOME -- **below the 50 mm can**.
   67.5 mm is reachable only clear of the table. My measured 42.0 mm at HOME is consistent, and this
   makes the "align above, then descend in Z" ordering a **mechanism-backed requirement**.
2. **3-level gripper, not continuous**: `PiperGripper.format_action` uses `np.sign(action)`, so
   `frac>0.5 -> 67.5`, `=0.5 -> 37.5`, `<0.5 -> 2.5 mm`. My earlier "continuous 2.5->67.5" was wrong.
3. **`_BIN_OFFSET_X` (not `_DET_CAN_DX`) is the right dial**: raising `_DET_CAN_DX` 0.10->0.22 does not
   reduce drift (can and bin move together); raising `_BIN_OFFSET_X` 0.075->0.095 removes the can's
   19.16 mm penetration into `bin_wall1` and cuts 50-step reset drift 25.62 -> 10.01 mm. **My earlier
   recommendation of `_DET_CAN_DX` is withdrawn.**
4. **Reset false positive is 50 %** (12/24 seeds succeed with zero motion), not "~4/8".

### In flight
A 4-seed production run at **mount 0.80** with the landed fix, the above-then-descend ordering, the
five-condition gate, and a retract-before-scoring step. Started; still running at the time of writing
(the auditor's comparable 8-seed run took ~1700 s). Its result decides whether the first genuine
`can_inside` end-to-end success is reachable, and it will be recorded next round either way.

### Round 107 self-assessment (goal item 6)
- `fixed_base_robot.py` propagation: **correct, necessary, minimal** (13 lines, gated on the model's
  own declaration, no index writes). Panda measured **78 mm / `[0.0,0.04,-0.04]`** -- no regression.
- `env.py` no-op: **correct and necessary** -- it retires a patch that provably halved the Panda jaw.
  I deliberately kept the method names (rather than deleting them) so existing callers cannot
  re-introduce the old behaviour, and so the removal is auditable.
- `agent_A`'s `gripper_width()` = `|q1|+|q2|`: **correct, not yet in production**, no over-reach.
- **Nine placement attempts, six of them mine and wrong**, all reverted; the winner was the auditor's
  upstream placement. Recorded so it is not re-litigated.

### Status
- **Production gripper: fixed durably; Panda verified uncorrupted.**
- **Grasp: 2/4-4/4 five-condition passes** (agent_A and the auditor's runs), discriminator
  `descend_d3 <= ~8 mm`.
- **Task: 0 so far**; the 4-seed production test above is the outstanding evidence.
- **5090 CUDA remains wedged** (`cuda: False`, no passwordless sudo) -- SAM3 and the teacher stage are
  blocked and need a reboot or a root module reload.

---

## 191. Round 108: the decisive test never returned; the 5090 became unreachable mid-run

### What happened
The 4-seed production task test at mount 0.80 (`/home/eir/cjfrank/p107.py`) was started in round 107.
Through this round:
- the background job reported `running` with **no output** across repeated long waits;
- **every** subsequent `plink`/`pscp` attempt failed with `FATAL ERROR: Network error: Connection
  timed out`, including a trivial `echo ALIVE; uptime` probe.

So the test **did not return a result**, and I could not even confirm the host was up. I am recording
this as **not run to completion**, not as a pass or a fail. The most likely explanations, none of which
I can distinguish without access: the run is still executing and saturating something, the SSH daemon
or network path is wedged, or the machine went down. **I cannot rule out that my own long-running GPU
job contributed.**

**Implication for the campaign:** this is the same shape as the CUDA wedge -- the 5090 has become
unreachable/unreliable for long jobs, and **both** the SAM3/teacher stage and now my verification runs
are blocked on host access. That reinforces that **recovering the 5090 is the single gating item**:
nothing further can be verified remotely until it is reachable again.

### State that is durable and verified (does not depend on the 5090)
**Landed in the production tree** (last verified by hash while the host was reachable):
| file | sha16 | change |
|---|---|---|
| `third_party/robosuite/robosuite/robots/fixed_base_robot.py` | `5bc5797f643147e2` | propagate the gripper model's `position_actuators` onto the `<arm>_gripper` part controller in `_load_controller` |
| `guava/sim/env.py` | `1e11f5f81053735f` | legacy finger monkeypatch reduced to a documented no-op |
**Verified in production while reachable:** PiPER flag `True` (was ABSENT); PANDA `ctrl` tail
`[0.0, 0.04, -0.04]` (was `[0.035,-0.035,-0.04]`); **PANDA jaw 78.00 mm (was 40.00 mm)**.
=> **the cross-robot regression I introduced is repaired in the production tree, and the durable
gripper mechanism is active for the PiPER.**

**Also established across rounds 90-107 (host-independent, from measurements already taken):**
- The plant tracks to **0.031-0.088 mm** when unobstructed; the apparent "+x/-z tracking deficit" is
  **contact** (can/table), not a servo limit -- two independent measurements agree.
- At HOME the PiPER finger is **table-jammed 3.6 mm**, capping the jaw near 42-45 mm there, so
  "align above, descend in Z, then close" is a mechanism-backed requirement.
- The PiPER gripper is **3-level** (`np.sign`), not continuous.
- `_BIN_OFFSET_X` 0.075 -> 0.095 removes a **19.16 mm** can/bin-wall penetration and halves reset
  drift (25.62 -> 10.01 mm); `_DET_CAN_DX` is the wrong dial.
- `score()['success']` is **True at reset for 50 % of seeds** (12/24) with zero robot motion.
- Grasp (mount 0.80): **2/4-4/4 five-condition passes**, discriminator `descend_d3 <= ~8 mm`.
- **Task success: 0** in every configuration completed so far.

### Round 108 self-assessment (goal item 6)
- No code changes were made this round; nothing new to roll back.
- The only edits standing in production are the two listed above, both gated on the gripper model's
  own declaration and neither writing a `data.ctrl` index. **Panda verified unaffected.**
- Lesson recorded: I have now twice had a long remote job coincide with loss of host access. Future
  long runs should be launched with output redirected to a file **on the host** and a small, separate
  status command kept short, so a lost session does not also lose the result.

### Status
- **5090: unreachable (SSH connection timeouts); CUDA was already wedged.** This blocks SAM3, the
  teacher stage, and all further remote verification.
- **Production gripper: durably fixed; Panda uncorrupted** (verified before the host became
  unreachable).
- **Task: 0**, with the remaining known gaps being the retract-before-scoring step, the Z lowering for
  `can_inside`, and the HOME table-jam.
- **Goal remains active** -- the objective (stable generation of qualified complete Piper
  trajectories) is not met.

---

## 192. 环境恢复 + SAM3 修好 + **我此前对 `gripper_width` 的诊断被实测推翻**

### 环境状态（本轮实测）
```
uptime            : up 1 minute, since 2026-10-13 16:32:04   <- 机器已重启
nvidia-smi        : RTX 5090, 580.178.04, 158 MiB used, 31930 free, 0%
torch.cuda        : .venv-sam3 -> torch 2.9.1+cu128, cuda 12.8, available True, 真实矩阵乘成功
新 Xid            : 无（dmesg 里的 "XID 641" 是网卡 RTL8125B 标识，不是 GPU）
mujoco            : 3.6.0     robosuite -> third_party/robosuite（本地 fork，正确）
冒烟测试          : SMOKE_OK robots=FixedBaseRobot
我的两处改动仍在  : env.py 1e11f5f81053735f / fixed_base_robot.py 5bc5797f643147e2 / git dirty 35
```
**CUDA 已恢复**（用户重启了机器，正是驱动所要求的操作）。

### SAM3：已修好并**用真实推理验证**
根因：本机**能出网**（baidu / pypi 均 200），**但 `huggingface.co` 不可达**；而
`build_sam3_image_model()` 默认 `load_from_HF=True`，于是抛 `LocalEntryNotFoundError`。
权重其实**已在本地**：`/home/eir/cjfrank/sam3-weights/sam3.pt`。

修法（`guava/scripts/sam3_server.py`，备份 `/tmp/sam3_server_before.py`）：在调用处读
`SAM3_CKPT`（默认该路径），存在则 `build_sam3_image_model(checkpoint_path=..., load_from_HF=False)`。
**验证（不是只看 /health）**：
```
/health  -> {"status":"ok"}
/segment -> HTTP 200 in 0.5s, masks=1, score=0.7109, 512x512, true_px=2167 (0.83%)
```
（第一次 422 是因为我 payload 写错：正解是 `{"image_b64":..., "text_prompt":..., "top_k":1}`。）

### ★ 撤回：`gripper_width` **不是** bug，我把 73-81.5 mm 归因错了
我此前（以及第 100 轮审计）都说 `gripper_width() = env.gripper_qpos() * 2.0` 是错的——因为
"它只读一根对抗手指再乘 2，所以会报出 78-90 mm 这种超过模型全开 67.5 mm 的物理不可能值"。

**实测推翻了它**：
```
_ref_gripper_joint_pos_indexes['right'] = [6, 7]   qposadr(f1)=6  qposadr(f2)=7
  -> idx0 == finger_joint1  True
  -> idx1 == finger_joint2  True

OPEN 指令下的瞬态全程 (1,2,3,5,10,30,60,120 步)：
  step1    OLD= 67.28  TRUE= 67.30  q1=+0.03364 q2=-0.03366  diff=-0.02
  step30   OLD= 67.50  TRUE= 67.50  q1=+0.03375 q2=-0.03375  diff=-0.00
  step120  OLD= 67.50  TRUE= 67.50  q1=+0.03375 q2=-0.03375  diff=+0.00
```
单调张开（两指对称）时 `|q1| == |q2|`，所以 `2*|q1|` **就是**真实开口，**最大偏差 0.02 mm**。
在 2.5 / 37.5 / 67.5 mm 三档全部一致。

⇒ **结论：`gripper_width()` 是对的；我的 `|q1|+|q2|` "修法"相对它是 no-op。**
⇒ 因此 **P107 里 73-81.5 mm 的读数不是这个公式造成的**，那个"超过全开"的现象**仍未解释**。
（可能来自 `arm.gripper_width()` 之外的另一条路径，或在接触负载下两指不再对称——**均未验证**。）
⇒ **不在生产树里应用这个改动**（不必要），避免又一次"改了但不必要"。
（`agent_A` 里的那个版本已于更早轮次落地，保持原状；它不造成危害，只是冗余。）

**这是一次"测量方法本身不可靠"的反向案例**：我基于推理（而非测量）认定了别人的 bug，
而实测证明该推理不成立。已记录以免重犯。
