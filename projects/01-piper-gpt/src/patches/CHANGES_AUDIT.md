# 本阶段代码改动清单（供复审第 ⑥ 项：逐条核对"是否正确/是否必要/是否破坏别处"）

生成时间：2026-10-11。凡标 **Panda 回归** 的，都是**两台机器人共享**的代码路径，
必须用 `guava-patches/panda_regress.py` 在 5090 上实测，不能只看 PiPER。

## A. PiPER 专属（理论上不影响 Panda，但仍需一次冒烟）

| # | 文件 | 改动 | 目的 | 证据 | 是否必要 | Panda 影响 |
|---|---|---|---|---|---|---|
| A1 | `piper/robosuite_piper/piper_robot.py` | `TABLE_TOP_Z=0.75`；`_disable_self_collision` 只给 `*_collision` 设 `(4,1)`、`*_visual` 设 `(0,0)` | 让罐/箱进可达带；消除自碰撞穿模与虚假视觉碰撞 | TABLE_TOP_Z 扫描：0.75 时罐/箱全在带内(sep 3.6cm)；visual geom 实测由 `(4,1)`→`(0,0)` | 必要 | 无（PiPER 专属类） |
| A2 | `piper/robosuite_piper/piper_gripper.py` | 重写 `format_action` | 见 C1 | 见 C1 | 必要 | 无（PiPER 专属类） |
| A3 | `piper/robosuite_piper/piper_joint_ctrl.json` | `kp=4000, kp_limits=[0,4000]` | 让 `arm.move()` 能驱动大关节变化 | 生产 `move()` 最差 0.6 mm（此前 100% 偏差） | 必要 | 无（PiPER 专属） |

## B. 共享代码：`guava/sim/env.py`

| # | 改动 | 目的 | 证据 | 是否必要 | 风险 / **Panda 回归** |
|---|---|---|---|---|---|
| B1 | `step()` 中新增 `_install_finger_override()` + `_apply_finger_target()` | 让手指位置目标在 `robot.control()` 之后、`sim.step()` 之前写入 `ctrl` | 夹爪实测 2.5↔67.5 mm 线性（此前恒 ~19 mm） | 必要 | **⚠️ Panda 回归**：`_FINGER_CTRL_IDX=(6,7)` 是 **PiPER 的索引**；Panda `nu` 不同，可能**误写 Panda 的其它执行器**！ |
| B2 | `_pre_action` 包一层 | 绕过 `robot.control()` 对 `ctrl` 的覆盖 | `_pa_calls=25`/步，`ctrl` 在调用点即目标值 | 必要 | **⚠️ Panda 回归**：包装了**任务对象**的 `_pre_action`，两台共用 |

**B1 的已知隐患必须优先核**：`_FINGER_CTRL_IDX = (6, 7)` 是按 PiPER 的
`_ref_actuators_indexes_dict['right_gripper'] == [6,7]` 写死的。
Panda 若不同，这段会写错执行器。**正确做法**：改为从
`self.rob.robots[0]._ref_actuators_indexes_dict[<gripper part>]` 动态取索引。

## C. 共享代码：`robosuite` fork（更危险，因为改的是框架）

| # | 文件 | 改动 | 目的 | 证据 | 是否必要 | 风险 / **Panda 回归** |
|---|---|---|---|---|---|---|
| C1 | `controllers/parts/gripper/simple_grip.py` | 增加 `if getattr(self,'position_actuators',False): self.vels = clip(desired_qvel, min, max)` | 让位置型执行器拿到位置目标而非速度语义 | 未开启时手指不动；开启后 2.5↔67.5 mm | 必要（opt-in，默认关） | **⚠️ Panda 回归**：Panda 用同一 `type: GRIP`，但**默认不开启**该开关，理论上无影响 —— 必须实测确认 |
| C2 | `piper_gripper.py` 的 `PiperGripper` | `position_actuators = True` + 输出位置目标 | 见 A2/C1 | 同上 | 必要 | 无（PiPER 专属类） |

## D. 共享代码：`guava/robot/ik/ik_pose.py`

| # | 改动 | 目的 | 证据 | 是否必要 | 风险 / **Panda 回归** |
|---|---|---|---|---|---|
| D1 | `_build_full_dof_limits()`（限位列表长度=完整 DOF；按 DOF 索引取臂关节） | PyBullet 仅在四个列表长度等于完整 DOF 时才用限位 | J5 越限 1.593→1.319；Panda `dof_ids=9, arm_idx=7` | 必要 | Panda 也走此路径（已测 `dof=9/arm=7` 正常） |
| D2 | `mj_fk_error` / `refine_mujoco`（MuJoCo 同源 FK 精化） | PyBullet↔MuJoCo 姿态偏移非常数（实测漂移 0.01°→34.4°） | IK/FK 残差 3.19 mm → **0.012 mm** | 必要 | **⚠️ Panda 回归**：Panda 也会走 MuJoCo FK 精化 |
| D3 | `check_solution` / `accept_candidate` / `solve_accepted`（统一门禁 1 mm/0.5°） | 所有候选统一验收，失败安全拒绝 | NaN/空/短/长/合法残差大/远目标 全部结构化拒绝 | 必要 | **⚠️ Panda 回归**：Panda 走同一门禁 |
| D4 | `FLANGE_OFFSET_LOCAL=[0,0,+0.09755]` + `_flange_offset_local()` 常数性断言 + `flange_goal_to_eef` | 修"link 目标 vs EEF FK"跨帧比较（恒定 ~97 mm 假误差） | 10 姿态离散 1.665e-16 m | 必要 | **⚠️ Panda 回归**：Panda 的 hand→eef 偏移不同，断言会测量它；若 Panda 非常数会**抛错** |
| D5 | `orientation_ladder`（0/±5/±10°） | 可达性随姿态变化 | dz+0.06 由拒→收 0.09 mm；远目标仍拒 | 必要 | **⚠️ Panda 回归** |
| D6 | `refine()` 改收 link 目标 | 其残差用 PyBullet link FK，须给同帧目标 | 由"恒 no_result"变为可产出候选 | 必要 | **⚠️ Panda 回归** |

## E. 共享代码：`guava/robot/arm.py`

| # | 改动 | 目的 | 证据 | 是否必要 | 风险 / **Panda 回归** |
|---|---|---|---|---|---|
| E1 | `move()` 改走 `solve_accepted`；同时传 EEF 目标与 link 目标 | 统一门禁；两族求解器各自同帧 | 落下 0.10 mm | 必要 | **⚠️ Panda 回归** |
| E2 | `move()` 未到位返回 `"move_short"`（原为无条件 `"success"`） | 审核方要求：未到位不得报成功 | 12.54 mm 时 `ok=False` 现在返回 `move_short` | 必要 | **⚠️ Panda 回归**（可能暴露 Panda 原本被掩盖的未到位） |
| E3 | `_move_to_joints` 容差/步数改为可配置；记录 `last_control` | 诊断能力 | 三态诊断实测可用 | 必要（默认值=原值 0.02/100） | **⚠️ Panda 回归**：默认值未变 |
| E4 | `grasp_diagnostics` 重写（三要素 + 抓取时刻快照） | 审核方要求：不能仅凭文字判定抓住 | `result=grasped` 与 `grasp_confirmed=False` 正确分离 | 必要 | 需 Panda 冒烟 |
| E5 | `last_joint_residual_rad` / `last_control` 字段 | 诊断 | 实测输出正常 | 必要 | 无 |

## F. 采集/数据侧

| # | 文件 | 改动 | 目的 | 是否必要 |
|---|---|---|---|---|
| F1 | `guava/tools/tools.py` `_move_feedback` 透出 `projected/moved_to/control`；grasp 反馈 `not_confirmed` | 让模型看到真实结果 | **必要**（审核方第 4 项） |
| F2 | `guava/collection/trajectory.py` 用结构化 `landed` 判定；grasp 用 `grasp_confirmed` | 修"成功却被告知失败"的反向监督 | **必要** |
| F3 | `guava/collection/system_prompt.txt` 追加 WORKSPACE LIMIT / PLACING 段 | 给教师正确的工作区与放置约束 | **必要**（A/B 未单独验证） |
| F4 | `guava/sim/tasks/can_in_bin.py` 确定性布局开关（当前 True） | 避免罐子被随机放到离 home 仅 ~13 mm 处 | **存疑**：会**移除任务多样性**，且与"保留随机布局"的目标冲突 ⇒ **需复审决定是否回退为 False** |
| F5 | `scripts/split_train_val.py`（新增，防父轨迹泄漏） | 数据划分正确性 | **必要**（实测 9 行仅 2 个父组） |

## G. 需要复审明确裁决的项（我主动标出）
1. **B1 的硬编码索引 `(6,7)`** —— 应改为动态取索引，否则可能写错 Panda 的执行器。
2. **F4 的确定性布局** —— 与"保留随机布局/不删困难场景"的约束**可能冲突**，需裁决。
3. **C1（改 robosuite 框架）** —— 是否应该改为**不改框架**、只在 PiPER 侧解决？
   这是本阶段侵入性最大的一处，值得复审质疑。
4. **D4 的常数性断言** —— 若 Panda 的 hand→eef 不是常数，会**抛错中断**，
   需确认 Panda 也满足。
