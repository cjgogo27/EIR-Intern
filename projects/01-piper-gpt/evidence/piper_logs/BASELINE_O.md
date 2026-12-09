# Baseline O - PiPER control baseline (frozen)

Recorded 2026-10-12. Server 5090. Repo /home/eir/cjfrank/guava-release.
Frozen snapshot: /home/eir/cjfrank/piper_rsi/ (manifest + baseline_src.tgz, sha 174da7cd8a33a43d).

## Frozen inputs
| item | value |
|---|---|
| HEAD | 8eeed908bef4fb63c8bfc7c4e2fa2f5684eb067f (matches spec) |
| robosuite submodule | 3318cd767039a3bad0514b50f08e89e4cad1b1a7 |
| sam3 submodule | 967fdd651f71ca14949122fed4c918a778ca9334 |
| tracked-modified | 30 |
| untracked source | piper/, guava/sim/controllers/piper_joint_ctrl.json, scripts/split_train_val.py |
| key sha16 | ik_pose 5a6b249b5eeb038a, arm 2852b7f978897c98, env cee1c6041fdd2100, config 0e424650780d4ba3, tools e7b8bf4b56847ad5, trajectory 3814c97b8376d649, piper_gripper ccf86ce3ab60b075 |
| GPU | index 0, 6949 MiB used / 25138 MiB free |

## Shared harness
/home/eir/cjfrank/piper_rsi/measure.py copied into every agent_*/. All routes report through it.
Thresholds (fixed, all routes): static FK <= 1mm/0.5deg; dynamic executed <= 5mm/2deg held 0.2s;
unreachable must be refused (reported separately, never removed from denominator).

## Static stage (30 reachable + 3 unreachable)
{"reachable_n":30,"reachable_accepted":30,"unreachable_n":3,"unreachable_correctly_refused":3}
=> gate solves all reachable, refuses all 3 far targets. NOT the bottleneck.

## Dynamic stage (20 targets, tol 5mm/2deg)
{"n":20,"landed_rate":0.5,"err_p50":5.403,"err_p95":44.762,"err_max":44.762,
 "torque_sat_rate":1.0,"timeout_rate":0.5}

| target | result | err mm | landed | joint_res rad | timeout | torque | class |
|---|---|---|---|---|---|---|---|
| grid0 | move_short | 32.877 | False | 0.1348 | True | True | track |
| grid1 | success | 0.116 | True | 0.0108 | False | True | torque |
| grid2 | success | 1.454 | True | 0.0119 | False | True | torque |
| grid3 | move_short | 39.416 | False | 0.1598 | True | True | track |
| grid4 | success | 2.232 | True | 0.0115 | False | True | torque |
| grid5 | success | 0.129 | True | 0.0097 | False | True | torque |
| grid6 | move_short | 37.225 | False | 0.1053 | True | True | track |
| grid7 | success | 0.114 | True | 0.0079 | False | True | torque |
| grid8 | success | 0.074 | True | 0.0112 | False | True | torque |
| grid9 | success | 3.591 | True | 0.0139 | False | True | torque |
| grid10 | move_short | 22.820 | False | 0.0958 | True | True | track |
| grid11 | move_short | 10.431 | False | 0.0518 | True | True | track |
| grid12 | success | 0.080 | True | 0.0127 | False | True | torque |
| grid13 | move_short | 14.227 | False | 0.0358 | True | True | track |
| grid14 | success | 9.124 | False | 0.0261 | True | True | torque |
| grid15 | success | 1.207 | True | 0.0126 | False | True | torque |
| grid16 | success | 0.125 | True | 0.0098 | False | True | torque |
| grid17 | move_short | 44.762 | False | 0.1382 | True | True | track |
| grid18 | success | 5.403 | False | 0.0216 | True | True | torque |
| grid19 | move_short | 33.666 | False | 0.1443 | True | True | track |

## Interpretation (evidence-bounded)
1. All 20 targets are statically reachable yet only 10 land => failure is NOT
   reachability, it is JOINT-SPACE CONVERGENCE.
2. Cleanly bimodal: successes 0.074-3.59 mm (joint residual 0.008-0.014 rad);
   failures 10.4-44.8 mm (joint residual 0.036-0.160 rad, timeout=True).
   => the joint-position servo does not finish converging within joint_max_steps.
3. torque_saturated=True in ALL 20 cases, including 0.07mm successes
   => torque saturation alone is NOT the discriminator; it is a standing condition of
   this arm/config and must not be used as the sole failure cause. This corrects the
   earlier suggestion that torque saturation explains the misses.
4. grid14 (9.12mm) and grid18 (5.40mm) return success but landed=False: inside repo
   default move_error_tolerance_m=10mm, outside the plan 5mm gate. Both reported; repo
   default NOT silently relaxed; 5mm gate applied identically to every route.
5. move() returns move_short instead of false success (7 rows) - the fix landed before
   the baseline; it is what makes the failure mode visible at all.

## Next actions (plan priority)
1. A (strict IK) + E (feedback/verification) first: the 0.036-0.160 rad stall is a
   control-layer convergence problem; E is needed to measure landed/grasp_confirmed
   honestly for every route.
2. B (multi-candidate grasp) second.
3. C (differential IK) + D (OSC) in parallel; C is the most direct candidate against
   the stall since it drives small joint updates from actual TCP error.
4. F (independent verification/data protocol) throughout, modifying no route.

NOT YET RUN (pending): contact/grasp stage, SAM3+teacher full-task stage, Panda
regression, 30-scene held-out confirmation.
