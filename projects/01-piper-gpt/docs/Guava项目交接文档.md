# Guava 项目复现与改造：完整交接文档

> 面向执行者（跑项目的人）。包含：我们讨论的全部问题、结论、经验教训、以及已验证的源码事实。
> 文档中标注了 **[已验证]** 的内容表示直接从仓库源码 / 论文原文读取确认；标注 **[推断]** 的表示基于现有信息的合理判断，需要执行者验证。
> 最后更新：2026-10-11

---

## 0. 一页速览

**项目**：Guava — Distilling Frontier VLMs into a Compact Agent through a Robotic Manipulation Harness
**来源**：UMD 等，arXiv:2606.18363（v2/v3），项目页 `guava-harness.github.io`，代码 `github.com/hdacnw/guava-release`
**核心方法**：师生共用一套 manipulation harness 接口，用 GPT-5.4 作教师在仿真里采 2,268 条轨迹，SFT 到 Qwen3.5-4B 得到 Guava-4B，零样本迁移到真机。

**最终改造目标（我们商定的路线）**：
1. 保持 MuJoCo + 原robosuite 架构
2. 机械臂 Panda → **Piper 单臂**
3. 重新设计**适配小工作空间的自定义任务**
4. 重新采集数据 → SFT → GRPO
5. 额外补一个原论文没做的贡献：**量化 sim-to-real 尺寸差异**

**关键判断**：这条路线的难度**低到中等**，比换 Isaac Lab 低一个数量级。核心机制（扰动分支、状态回滚、scoring 谓词）全部零成本保留。

---

## 1. 我们讨论过的问题与结论速查

| # | 问题 | 结论 | 详见 |
|---|---|---|---|
| 1 | robosuite 是什么 | Stanford 的 MuJoCo 系仿真框架；**Guava 用的是作者 fork，不是上游** | §3 |
| 2 | 有哪些平替| 裸MuJoCo（推荐）/ ManiSkill3 / Isaac Lab / RLBench；`scoring.py` 可直接搬 | §4 |
| 3 | 15 个 task 如何规定 | 三层：YAML + 环境类 + `score_state` 权威判定 | §5 |
| 4 | 能不能换自己的 task | 能，三档成本；建议档 1/档 2 | §6 |
| 5 | 原论文真机和仿真 task 一致吗 | **不一致**；真机是子集、物体实例不同、无success predicate | §7 |
| 6 | 真机仿真桌面物体尺寸是否一致 | **没有保证**，论文无任何对齐表述 | §8 |
| 7 | 换 Isaac Lab + Piper 是否可行 | 技术可行但风险高，三处硬阻塞 | §9 |
| 8 | 只换 Piper 保留 MuJoCo 难度如何 | **低到中等**，改动面远小于直觉 | §10 |
| 9 | 单臂 Piper 是否可行 | 可行，harness 本就是单臂设计 | §11 |
| 10 | 缩小工作空间的影响 | 三类影响：必改参数 / 会掉分 / 反而变好 | §12 |
| 11 | 是否自己设计任务 | **推荐，且是最优选择**；给出设计约束与任务提案 | §13 |
| 12 | 造数据 pipeline 全貌 | 5 阶段，见源码级拆解 | §4.5 |

---

## 2. 项目基本信息

### 2.1 论文结果（用于对标）

| 评测 | GPT-5.4 | Qwen3.5-4B | Guava-4B |
|---|---:|---:|---:|
| 仿真成功率（15 task × 30 trials） | 90.4 | 22.2 | **87.1** |
| 真机成功率（9 task × 10 trials） | 93.3 | 28.9 | **90.0** |

扰动消融（论文最强结论）：

| 任务组 | Guava-4B | 无扰动版本 |
|---|---:|---:|
| Seen (7) | 82.9 | 81.9 |
| Unseen (8) | **90.8** | 77.1 |
| Overall | **87.1** | 79.3 |

GRPO 增益：shell game 63.3 → 90.0；red objects in basket 80.0 → 86.7。
效率：单张 RTX 5090 上，模型调用延迟降低 7.10×，每 episode 生成 token 减少 66.7%。

### 2.2 三个核心设计（复现时不能丢）

1. **单步重规划循环**（ReAct 式）：观察 → 推理 → 执行**一个**动作 → 读反馈 → 重规划。消融显示多步程序化生成更差（82.9 vs 88.6）。
2. **语义化动作抽象**：工具是物体引用式的（`grasp(target_name)`、`align(target_name, position, clearance)`），几何与控制封装在工具内。
3. **多模态反馈**：RGB + 夹爪数值状态 + 工具返回文本。消融显示对小模型尤其关键（image only 3.8% → full 22.9%）。

---

## 3. robosuite 的角色（重要）

### 3.1 它是什么

Stanford 主导的开源机器人操作仿真框架，构建在 MuJoCo 之上。提供：机器人模型（Panda）、composite controller（OSC+IK）、物体 XML 资产、`ManipulationEnv` 基类、放置采样器。

### 3.2 三个必须知道的事实

**① Guava 用的不是上游 robosuite** **[已验证]**

```
.gitmodules:
[submodule "third_party/robosuite"]
	path = third_party/robosuite
	url = https://github.com/hdacnw/robosuite.git
	branch = master

pyproject.toml:
robosuite = { path = "third_party/robosuite", editable = true }
eval group: mujoco==3.6.0, robosuite
```

**必须** `git submodule update --init third_party/robosuite`。pip 装官方 robosuite 大概率跑不通（fork 有新增物体与控制器改动）。这是复现的第一个坑。

**② 论文措辞是 MuJoCo 而非 robosuite** **[已验证]**

论文 §3.1 原文："For simulation, we implement a custom benchmark in **Mujoco**"。robosuite 在这里只是**场景与机器人模型的脚手架**，15 个 benchmark 任务全是作者自己写的子类。

**③ 仿真里没有 Franka，用的是 Panda** **[已验证]**

`guava/sim/tasks/can_in_bin.py`：
```python
env = CanInBin(robots=["Panda"], controller_configs=controller_cfg, ...)
```
控制器配置：`guava/sim/controllers/panda_joint_ctrl.json`。

**Franka Research 3 只出现在真机**（论文 §3.1）。Panda 就是 FR3 的仿真同款，所以 embodiment 是天然对齐的——这一点很重要，见 §8。

---

## 4. 平替方案与耦合度诊断

### 4.1 耦合集中在这几个文件

| 文件 | 依赖内容 |替换难度 |
|---|---|---|
| `guava/sim/tasks/*.py` | `ManipulationEnv`、`TableArena`、`CanObject`/`Bin`、`UniformRandomSampler`、`load_composite_controller_config` | **高**（每个任务都要改） |
| `guava/sim/env.py` | `RoboEnv` 薄包装：构造 raw env、controller config、reset seeding、`build_action`、`joint_positions`、`gripper_qpos`、`_settle`、相机、`base_wxyz_xyz`/`eef_pose_base` | **高** |
| `guava/sim/objects.py` | 只用 `MujocoXMLObject` 一个基类 | 低 |
| `guava/sim/scoring.py` | **只读 `sim.data.body_xpos`/`site_xpos`/contacts/table offset，不依赖 robosuite API** | 极低（可直接搬） |

### 4.2 平替选项对比

| 方案 | 契合度 | 说明 |
|---|---|---|
| **裸 MuJoCo 重写** | 高 | 论文本身就这表述。桌面 + 刚体 + 接触判定，直接建 scene XML。代价：自己写 IK/OSC |
| **ManiSkill 3** | 中高 | 基于 SAPIEN非 MuJoCo，GPU 并行强。物理引擎不同 → 轨迹分布变，官方权重不可用 |
| **Isaac Lab / Isaac Sim** | 中 | PhysX 引擎，并行度最高，但要重写全部场景。见 §9 |
| **RLBench** | 中低 | CoppeliaSim（不是 MuJoCo），且有商用许可限制 |
| **LIBERO** | 低 | 本身 robosuite 派生，但任务固定不可改，且它是**被评测对象**，不适合当采集环境 |
| 上游官方 robosuite | — | fork 有改动，不建议 |

### 4.3 好消息：harness 工具层是干净抽象

`get_position` / `get_position_and_size` / `grasp` / `align` / `move` / `rotate` / `close_gripper` / `release` / `home_pose`

这层只依赖**末端位姿 + 夹爪开合 + 深度/点云**，与具体仿真器无关。真正跟仿真器绑定的只有 `grasp` 背后的抓取规划器和 IK。

---

## 5. 15 个 task 是怎么规定的

### 5.1 清单与分组 **[已验证]**

`guava/task_catalog.py`：
```python
TRAINING_TASKS = ('apple_juice_order', 'can_in_bin', 'close_drawer',
                  'push_basket', 'red_objects_in_basket',
                  'remove_cube_from_tray', 'shell_game')          # 7 个 seen

BENCHMARK_TASKS = ('pick_up_carrot', 'tomato_near_potato', 'lemon_in_bin',
                   'push_pot', 'cube_stack_reverse',
                   'apple_juice_reverse_order', 'bin_and_tray_simple',
                   'set_table', + TRAINING_TASKS)                  # 15 个
```

分类：7 seen + 8 unseen，unseen 分三类——新物体（`pick_up_carrot`/`tomato_near_potato`/`lemon_in_bin`/`push_pot`）、新指令（`cube_stack_reverse`/`apple_juice_reverse_order`）、长时序组合（`bin_and_tray_simple`/`set_table`）。

每个任务还有 turn cap：普通任务 25，长时序任务 30（`--max-turns N` 会同时覆盖 action cap 和 decision cap）。

### 5.2 三层定义

**第 1 层：YAML（`configs/<task_id>.yaml`）** **[已验证]**

`can_in_bin.yaml` 完整内容：
```yaml
task_name: "Place the can inside the box."
turn_budget: 20
max_retries: 3
total_trials: 1
num_workers: 1
output_dir: data/collect/can_in_bin
stop_on_reward: false

sim:
  task: can_in_bin
  motion_speed: 1.0
  visualize: true
  perception: sam3
  grasp: pca
  camera_views: [frontview]
  camera: {name: frontview, width: 512, height: 512}
  object_aliases:
    can: can
    box: bin_root
  randomize:
    x_range: [-0.17, 0.17]
    y_range: [-0.3, -0.15]
    rotation: true
    colors: false
    lighting: true
    seed: null

bin_randomize:
  bin_x_range: [-0.15, 0.15]
  bin_y_range: [0.08, 0.25]

robot:
  sam3_url: "http://127.0.0.1:8114"
  sam3_debug: false
  bbox_debug: false

llm: {temperature: 1.0, max_tokens: 2048}
```

**`object_aliases` 是最容易被忽视的一环**：LLM 说自然语言词，工具执行需要仿真体名。这层映射决定 `wrong_object` 扰动能替换成功。

任务间配置差异示例 **[已验证]**：
- `shell_game`：`camera_views: [sideview]`、`motion_speed: 5`、`colors/lighting` 全 false（必须固定视觉，否则"杯子下藏方块"的位置线索会泄漏）
- `set_table`：`motion_speed: 0.5`、`total_trials: 150`、`num_workers: 4`
- `pick_up_carrot`：`rotation: false`，注释说明 `_CARROT_FLAT_QUAT overrides the sampled quat anyway`
- `red_objects_in_basket`：`motion_speed: 5`，且 YAML 里**没有** `grasp` 字段（走默认）

**第 2 层：环境类（`guava/sim/tasks/<task_id>.py`）** **[已验证]**

```python
class CanInBin(ManipulationEnv):
    def _load_model(self):
        super()._load_model()
        mujoco_arena = TableArena(table_full_size=(0.8,0.8,0.05),
                                 table_friction=(1.0,5e-3,1e-4),
                                 table_offset=np.array((0,0,0.8)))
        mujoco_arena.set_origin([0,0,0])
        self.apple = CanObject(name="can")
        self.bin   = Bin(name="bin", bin_size=(0.15,0.15,0.07),
                         transparent_walls=False, density=5000.0)
        # placement_initializer 决定物体位姿采样
        self.model = ManipulationTask(mujoco_arena=..., mujoco_robots=...,
                                      mujoco_objects=[self.apple, self.bin])

    def _setup_references(self):
        self.apple_body_id = self.sim.model.body_name2id(self.apple.root_body)
        self.bin_body_id   = self.sim.model.body_name2id(self.bin.root_body)

    def _reset_internal(self):
        super()._reset_internal()
        # 随机化物体位姿 + bin 位姿
    def _check_success(self):
        return self.score()['success']
```

**第 3 层：权威成功判定（`score_state` + `scoring.py`）** **[已验证]**

```python
def score_state(state):
    from guava.sim.scoring import predicates, result
    p = predicates(state)
    touch, released, supported, upright, inside = p.touch, p.released, p.supported, p.upright, p.inside
    checks = {
        'bin_supported'    : supported('bin'),
        'bin_upright'      : upright('bin'),
        'can_inside'       : inside('apple','bin', half_xy=.055, low_z=-.035, high_z=.055),
        'can_contacts_bin' : touch('apple','bin'),
        'released'         : released('apple'),
    }
    return result(checks, metrics)
```

`scoring.py` 的 5 个原语 **[已验证]**：

| 谓词 | 判定逻辑 |
|---|---|
| `touch(a,b)` | 接触对出现在 MuJoCo contacts 里 |
| `released(n)` | `not o[n]['held']` |
| `supported(n)` | 接触桌面 且 xy 在桌面半长内 且 `p[2] > table[2] - 0.025` |
| `upright(n)` | `rotation[2,2] > cos(30°)`（倾角 < 30°） |
| `inside(n,c,half_xy,low_z,high_z)` | 转到容器局部坐标系后，xy 在半长内、z 在区间内 |

`result()` 返回 `{'version': 'task-owned-v1', 'success': all(checks), 'checks': ..., 'metrics': ...}`

**关键设计：稀疏奖励永远压稠密奖励** **[已验证]**
```python
def shaped_reward(task, action=None):
    """Dense guidance cannot count as success when the authoritative scorer fails."""
    if task.score()['success']:
        return 1.0
    return min(float(task._shaped_reward(action)), float(np.nextafter(1.0, 0.0)))
```
保证 RL 阶段不会靠 shaped reward 伪造成功。**我们的新任务必须保留这个逻辑。**

### 5.3 完整工具签名 **[已验证，论文附录 A.1]**

```
get_position(target_name)              # 从分割点云估计位置
get_position_and_size(target_name)     # 位置 + 尺寸，用于空间关系与可用间隙推理
grasp(target_name)                     # 估计抓取位姿→ 接近 → 闭合
                                       #   PCA-based top-down 或学习式抓取规划器
                                       #   返回 "grasped"（夹爪闭合受阻）或 "closed"（完全闭合）
align(target_name, position, clearance) # position ∈ {top,left,right,front,back}
                                       # clearance ∈ {small,medium,large} → 0.05/0.08/0.15 m
move(target_position)                  # 绝对笛卡尔平移，保持姿态
rotate(angle_deg, axis)                # axis ∈ {x,y,z}
close_gripper() / release() / home_pose()
```

坐标系约定：模型侧一律用**米**、桌面 `z=0`、x/y 对齐机器人基座；物理坐标系转换由工具内部完成。

---

## 6. 能不能换自己的 task

**能。分三档：**

### 档 1：只换场景与物体，复用现有任务语义（最省）

改 `configs/<task>.yaml` + `guava/sim/tasks/<task>.py` 的 `_load_model`：
- 换物体：`CanObject` → 导入的 mesh（走 `_BBoxXMLObject` 声明 half_size）
- 换随机化范围：改 `randomize` 的 x/y/rotation
- 换相机：`camera_views`（注意 shell game 必须 sideview）
- **成功判定大概率要改**，因为 `inside`/`upright` 阈值是硬编码的

同步登记到 `task_catalog.py`，否则 `--tasks` 找不到。

### 档 2：换新任务（中等）

新建 `guava/sim/tasks/my_task.py`，需实现：
1. 继承 `ManipulationEnv`，`_load_model` 组装 arena + objects
2. `_setup_references` 缓存 body id
3. `_reset_internal` 做随机化（记得调 `super()`）
4. `score_state(state)` 返回 `result(checks)`——**用物理谓词组合，不要用 reward 阈值**
5. `_check_success` 返回 `self.score()['success']`
6. 可选 `_shaped_reward` 供 GRPO 用
7. 新建 `configs/my_task.yaml`（`object_aliases` 要覆盖 LLM 所有可能说法）

登记进 `task_catalog.py`，然后：
```bash
.venv-eval/bin/python -m guava.inference.run_study \
  --provider local --models AIcell/guava-v13b-qwen3.5-4b \
  --tasks my_task --episodes 30 --output runs/my-task
```

### 档 3：换仿真器（最难）

重写 `RoboEnv` + 全部任务类。`scoring.py` 可基本照搬。见 §9。

### ⚠️ 换 task 的两个陷阱 **[已验证]**

1. `filter_trajectories.py` **默认排除已知评测专用任务**。如果自建任务要用于采集训练数据，任务名**不能**在 `BENCHMARK_TASKS` 里。
2. 物体变小后 SAM3 的 bbox 可能不稳定，`object_aliases` 和物体实际尺寸要核对。

---

## 7. 原论文真机和仿真 task 是否一致

**结论：语义一致，但真机是子集、物体实例不同、无success predicate。**

### 7.1 对应关系 **[已验证，来源：项目页 rollout 标题 + 论文 §3.2]**

| 真机任务（项目页原文） | 对应仿真 task | 分组 |
|---|---|---|
| place all red objects into basket | `red_objects_in_basket` | seen |
| set the table by putting bowl on plate and spoon next to it | `set_table` | unseen长时序 |
| place utensils on tray and food into basket | `bin_and_tray_simple` | unseen 长时序 |
| arrange objects from left to right by increasing size | `apple_juice_order` | seen |
| push basket to the right | `push_basket` | seen |
| close drawer | `close_drawer` | seen |
| stack the red cube on the green cube | `cube_stack_reverse` | unseen 新指令 |
| find the hidden cube under the cups and pick it up | `shell_game` | seen |
| move the hotdog away from the donut | ≈ `tomato_near_potato` | unseen 新物体 |

**已知不一致**：论文 Finding 4 提到真机 `lemon in bin` 也拿满分，但项目页rollout 列表里没有它。**论文正文与项目页的真机任务清单存在一处矛盾**，实际数量以论文 Figure 5 / 正文表格为准。

### 7.2 四个关键差异

**① 真机是子集，且有语义替换**
`move the hotdog away from the donut` 对应仿真的 `tomato_near_potato`——**任务模板相同，物体换成仿真里不存在的真实物体**。这恰好是论文要证明的：零样本迁移到新物体。

**② 真机没有 success predicate** **[推断]**
仿真侧每个任务有 `score_state` 权威物理判定；真机侧论文只说每任务 10 trials 记成功率，**判定标准论文正文没给**，仓库也无真机代码（README 明确 *"Physical-robot operation code is not included in this repository"*）。这是复现真机 90% 的最大信息缺口。`touch`/`inside`/`upright` 在真机上要么人工标注，要么靠外部位姿测量（AprilTag/ArUco），论文未交代。

**③ 真机引入了训练数据里不存在的失败模式** **[已验证]**
论文 §3.2 + Figure 8：真机出现夹爪接触箱沿触发 **controller abort**（接触力超阈值导致笛卡尔碰撞反射停机）。原文强调 *"this interruption comes from the physical robot's safety controller stopping motion in response to contact. The simulation data did not include this controller-specific failure."*
→ **若要复现真机这部分，需自己造对应扰动。**

**④ 感知链路不同** **[推断]**
仿真 SAM3 直接在渲染图分割，点云由 MuJoCo 深度图精确反投影；真机是标定过的 D435 RGB-D，点云有噪声，SAM3 bbox 与深度对齐需额外标定。论文未给标定误差量化。

### 7.3 数字口径（别混着比）**[已验证]**

- 仿真：15 tasks × **30 trials**
- 真机：9 tasks × **10 trials**
- harness 消融（Table 1）：7 tasks × **15 trials**
- LIBERO-PRO：object/goal/spatial 三 suite 平均，**0–1 scale**，位置扰动与指令扰动分开报告
- harness 消融额外配置：multi-action replanning 最多 5 轮 program

---

## 8. 仿真与真机的桌面 / 物体尺寸是否一致

**结论：没有保证，论文里找不到任何尺寸对齐的表述。**

**[已验证]的证据**：
- 论文 §3.1 真机侧只有一句：Franka Research 3 + 标定过的 RealSense D435。**无任何尺寸、位姿、公差对照**
- 代码里仿真尺度是 robosuite 默认值：`table_full_size=(0.8,0.8,0.05)`、`table_offset=(0,0,0.8)`、`_BIN_SIZE=(0.15,0.15,0.07)`、`CanObject`
- `randomize` 的x_range ±0.17 m 等范围围绕该尺度设计
- **唯一被对齐的变量是机械臂**（Panda ≈ FR3），且是隐含的、不是显式声明

**间接证据说明真机做了坐标对齐，但没做尺寸对齐** **[已验证]**：
`convert_to_native.py` 强制 `coordinate_frame == 'table_aligned'`，模型侧约定桌面 `z=0`、x/y 对齐基座，而 MuJoCo 内部桌面在 `z=0.8`。→ 真机采集时做了桌面高度归一化，**但这只对齐了坐标系原点，没对齐尺寸**。

**论文自己承认 gap** **[已验证]**：
- controller abort（仿真数据里没有的失败模式）
- 局限章节：*"We also observe individual tasks for which simulation performance is not higher than real-world performance."*（某些任务真机反高于仿真）

零样本 90% 是在有 gap 的情况下达成的，靠**任务语义层面的鲁棒性**，不是尺寸层面的严格一致。

### 💡 对我们的直接含义

**好消息**：不用追求尺寸对齐就能拿到迁移——瓶颈在语义抽象层（物体引用式工具 + 闭环重规划），不在几何保真度。这也解释了为什么无尺寸声明也能零样本迁移。

**坏消息**：我们要改尺度时，**没有前人的对齐基准可参考**，原项目没留这份文档。缩放后能否迁移只能自己测。

**建议**：把"同尺度下 sim→real 成功率差"作为我们补的独立贡献。论文那个"个别任务真机高于仿真"说明差值可能很小甚至反向，但必须在我们自己的 setup 上确认。

---

## 9. 方案 A：换 Isaac Lab + Piper（已评估，不推荐）

### 9.1 分层可行性

| 目标 | 可行性 | 说明 |
|---|---|---|
| 复现方法有效性（22%→80%+、扰动消融有效） | **高 ~85%** | 核心逻辑对仿真器依赖轻 |
| 复现绝对数字（仿真 87%） | 中 ~50% | 需重调参，PhysX 接触行为与 MuJoCo 不同 |
| 复现真机零样本 90% | **低 ~25%** | sim2real gap 是主要风险，不是代码问题 |
| GRPO | 中高 ~70% | gym 接口能包，但rollout 吞吐架构要改 |

### 9.2 三个硬阻塞

**① checkpoint 状态回滚架构不兼容 —— 最大工作量**

Guava 的扰动分支完全建立在 MuJoCo 全状态快照上。`guava/collection/checkpoint.py` 里 pickle 的是 `xml` + `model_arrays` + `model_binary`，对应 `mj_getState`/`mj_setState`。

Isaac Lab（PhysX）**没有 XML 序列化回滚**。要自己存 articulation state + rigid body state + physics tensors，且**contact solver 的 warm-starting 数据恢复不了** → 分支恢复的接触状态与父轨迹不完全一致。而"抓住物体后被扰动"这类扰动恰好对接触历史敏感，语义会漂移且难发现。

**架构级重写，预期 3–5 周纯工程。**

**② 控制器要自己写**
Piper 6-DoF + 平行夹爪 vs Panda 7-DoF + 三指。Isaac Lab 有 IK 环境但 composite controller（OSC+IK）要重写。另外 `gripper_width` 在原代码是 0–100 整数语义（过滤器校验 `0 <= w <= 100`），Piper 是毫米行程，映射要重新定义。

**③ 视觉管线吞吐成瓶颈**
Isaac Sim 渲染是 RTX 光追，headless 也需 Vulkan/EGL，通常比 MuJoCo EGL 慢一个量级。2000+ 轨迹 × 每条 20–30 turn × 每 turn 一图，成本要先算清。

### 9.3 工作量估算

| 阶段 | 内容 | 估计 |
|---|---|---|
| 1 | Isaac Lab 场景 + Piper 资产 + 关节控制 + 渲染管线跑通 | 2–3 周 |
| 2 | harness 工具 backend（Piper IK + 抓取规划器 + 点云） | 2 周 |
| 3 | 自定义任务（先 5 个）+ scoring 谓词 | 1–2 周 |
| 4 | 状态快照/回滚（**最大风险，留 buffer**） | 3–5 周 |
| 5 | 采集 + SFT | 算力时间 |
| 6 | GRPO + gym wrapper | 1–2 周 |

**如果走这条路**：把状态回滚提前 spike。写最小原型验证"存 PhysX 状态 → 恢复 → 重复抓取是否 bit-level 一致"。过不去则整个扰动分支方案要重新设计。先验证最不确定的部分。

---

## 10. 方案 B（推荐）：只换 Piper，保留 MuJoCo + robosuite

### 10.1 改动面比直觉小得多

- **仿真侧：改 1 处**（Panda → Piper）
- **真机侧：改全部**——但真机部署代码本来就不在仓库里

| 工作项 | 难度 | 说明 |
|---|---|---|
| MuJoCo XML 换 Piper 模型 | 低 | AgileX 有开源 MuJoCo 模型（需自行验证质量） |
| IK / 控制维度适配 | **中** | 7-DoF+三指 → 6-DoF+平行夹爪，OSC 重调 |
| 夹爪宽度语义映射 | 低 | 原代码 0–100 整数；Piper 是毫米行程 |
| `align` clearance 重标定 | **中** | 0.05/0.08/0.15 m 是按 Panda 尺寸调的 |
| 抓取规划器重调 | 中 | PCA top-down 逻辑可复用，抓取姿态随夹爪几何变 |
| scoring 谓词 | **零成本** | 纯物理量，与机械臂无关 |
| 状态快照 / 扰动分支 | **零成本** | 留在 MuJoCo 完全不用动 |
| SFT / GRPO 全套 | **零成本** | 脚本与仿真器无关 |

**§9 的三个硬阻塞全部消失。** 论文最精妙的机制（扰动分支、状态回滚、scoring 谓词）全部保留。

### 10.2 ⚠️ 必须先算的物理约束

**Piper 臂展 vs FR3 臂展差异显著，必须先核实官方datasheet。**

> **[纠正]** 讨论中曾提到"Piper 臂展约 355 mm"，**这个数字未经核实，不要直接引用**。请查 AgileX 官方 datasheet 确认后再决定缩放比例。**这个数直接决定桌面能开多大。**

原任务的物体布局（`can_in_bin` 的 x_range ±0.17、`set_table` 三件套、抽屉柜）是在 Panda 工作空间下调的。直接搬到 Piper，桌面可用区域会小到很多原任务**物理放不下**。

三条出路：
1. **缩小物体与桌面尺度**（改 `_load_model` 的 `table_full_size` + 物体 scale）——推荐，代价最小
2. 换一套适配小工作空间的任务（这也是自定义任务的正当理由）
3. 只做长时序组合类任务，小物体反而更有研究价值

---

## 11. 单臂 Piper 是否可行

**可行。** harness 本就是单臂设计 **[已验证]**：
- `robots=["Panda"]`、单个 eef site
- 工具只接受一个 `target_position`
- 原论文 15 个任务都是单臂；`bin_and_tray_simple`（餐具归盘 + 食物进盒）看着像双手，实际是单臂顺序执行

代码里 `min(... for arm in self.robots[0].arms)` 这类写法只是预留多臂接口，不构成要求。

VR 双臂Piper 遥操作经验是加分项，但不是复现前提——用不上反而更简单。

---

## 12. 缩小工作空间和桌面尺度的影响

### 12.1 三类影响

#### ① 必须同步改的（不改会直接崩）

harness 里所有空间参数是**绝对米数**，不是比例 **[已验证]**：

| 参数 | 原值 | 位置 |
|---|---|---|
| clearance 三档 | 0.05 / 0.08 / 0.15 m | 论文附录 A.1 |
| 抓取扰动位移 | 0.03–0.06 m | `guava/collection/branch.py` `_GRASP_DISPLACE_RANGE` |
| align 后物体位移 | 0.07–0.14 m | `branch.py` `_ALIGN_DISPLACE_RANGE` |
| 错误姿态偏移 | ±30–90° | `branch.py` `_ORIENTATION_OFFSET_RANGE` |
| 各任务 randomize 范围 | ±0.17 m 等 | 各任务 YAML |
| 相机内运动速度 | 0.5 / 1.0 / 5.0 | 各任务 YAML |

缩放系数 k 之后这些**全部要乘 k**，否则 `align` 手放太远、抓取落空。`motion_speed` 也要重标（小尺度下要么太慢要么冲击过大）。

物理侧隐患：小物体质量下降后要检查 MuJoCo timestep 和 solver iterations（轻物体 + 细接触容易穿透/抖动）；平行夹爪夹小物体时接触面积小，对位置误差更敏感。

#### ② 会掉分的（改对了也会掉）

- **长时序组合任务掉最多**：`set_table`/`bin_and_tray_simple`/`shell_game` 每个动作都有误差，按步数累积。桌面缩小 → 自由度减少 → 容错压缩。论文里这三个本就是最难（63.3% / 80.0% 附近），缩放后大概率落到 40–60%
- **相对精度任务次之**：`cube_stack_reverse`、`apple_juice_order` 依赖物体相对尺寸关系，缩小后绝对误差占比变大
- **单纯抓取放置受影响最小**：`can_in_bin`、`pick_up_*` 语义清晰、容错高

#### ③ 反而变好的（真实收益）

- **sim-to-real 精度提升**：D435 深度噪声在 0.3–0.8 m 区间最差，工作空间缩小意味着所有物体落在 0.2–0.5 m 甜区。这部分增益能直接补偿掉的分
- **视觉感知更容易**：512×512 下物体更近 → 像素占比更大 → SAM3 分割和点云质量都提升。`shell_game` 这类遮挡判定会明显变稳

### 12.2 建议的缩放策略

**不要匀速缩。保留物体绝对尺寸，缩小的是工作空间和物体间距**——即"物体不变、桌子变小"。这样 clearance 和抓取规划器基本不用改，只改 YAML 的 x/y_range，**风险最小**。

真机侧则相反：桌面按缩小后的尺寸做实物，Piper 工作空间刚好覆盖，深度精度红利吃满。

### 12.3 预期数字与⚠️ 关键提醒

保守估计：seen tasks 掉 5–10 点，长时序组合掉 15–25 点。即 seen 仍保 75%+，overall 从 87% 掉到 60–70% 区间。

**⚠️ 最重要的一点**：缩放后**不要直接拿绝对成功率对标论文**，必须在同尺度下跑一遍基线，否则数字不可比。

正确做法：报告同配置下的**相对增益**（Qwen3.5-4B 基线 → SFT 后）。**那个才是我们的贡献**，也是审稿人最会盯的点。

---

## 13. 自定义任务设计（推荐路线）

### 13.1 为什么这是最优选择

论文原任务是在 Panda 大工作空间上调的，**硬缩过来是二手的**。重新设计适配小工作空间的任务是正当且必要的，同时天然构成独立贡献。

### 13.2 硬约束（不满足会出问题）

1. `score_state` **只能用 `scoring.py` 的 5 个谓词组合**，不能用 reward 阈值——否则 GRPO 被shaped reward 污染
2. 物体名必须有 `object_aliases` 映射，覆盖 LLM 所有可能说法（`branch.py` 别名解析只在无歧义时替换）
3. 任务 ID 不能撞 `BENCHMARK_TASKS`，否则采集数据被过滤器排除
4. **成功判定要能被扰动恢复**——如果失败无法通过"重新观察+ 修正动作"恢复，该任务产不出训练信号

### 13.3 针对小工作空间的设计原则

- **用物体尺寸换空间**：保留 3–8 cm 量级日常小物（小杯子、小球、遥控器 sized），桌面开 30×40 cm 左右。单臂 Piper 可达范围摆满一张小桌，容错远高于摆半张大桌
- **优先"关系型"而非"精确型"**："把 A 放到 B 旁边""把 A 和 B 都归到托盘"靠语义与相对关系判断，不靠亚毫米精度。"按大小排序""叠塔"依赖绝对精度，小尺度下很难
- **动作数控制在 6–12 步**：原论文长时序掉分最狠就是误差累积。短任务保住成功率，也更适合单臂
- **物体数量 ≤ 5 个**：SAM3 + 点云在遮挡下退化，物体多会让 `get_position` 出错，而错误的位置估计会直接毁掉整条轨迹

### 13.4 任务提案

**seen 类（可学）**
- `place_bowl_on_plate` — 碗放到盘子上，判定 `supported` + `inside`
- `put_all_cups_on_tray` — 多物体收集，`red_objects_in_basket` 的缩小版
- `push_block_to_edge` — 非预抓取类，`push_basket` 的简化
- `open_lid_and_drop_in` — 开盖后放入，复合动作

**unseen 类（测泛化）**
- 换新物体：同语义不同实例
- 换指令：如 "put the cup *under* the plate" 这类反转
- 换组合：`set_table` 缩小到 2–3 件

**扰动友好类（重点）**
设计一批"抓取中途失败后重试仍能完成"的任务。论文最强贡献就是扰动恢复把 unseen 从 77.1% 拉到 90.8%，而这条增益**完全取决于任务里是否存在中途可修正的失败点**。例如"从一堆里挑出目标物并放入容器"——抓错物体可松开重来，比"精确叠塔"更适合产恢复轨迹。

### 13.5 评测协议（务必照做）

必须**同配置跑三条基线**，否则数字没意义：
1. Qwen3.5-4B 裸模型（测 harness 本身给多少）
2. SFT 后
3. GPT-5.4（测 gap 在哪）

每任务 **30 trials**，与论文口径一致。

**建议增加的消融：scale-generalization**
训练用小物体，测试换中等物体。这直接对应论文核心论点（能力绑定在技能而非物体尺寸），且比照搬 15 个任务更有说服力。

### 13.6 ⚠️ 隐性成本提醒

自定义任务最大的隐性成本**不是写代码，是真机侧要能复现每个任务**。设计时同步想清楚真机怎么搭：需要几个物体、是否需要标定、物体摆放位置怎么标定。如果某任务在真机上无法低成本复现（如需特定力学属性的物体），它的仿真数据对真机迁移就没有价值。

**先定 4–6 个任务**：两 seen、两 unseen、两扰动友好，覆盖核心论点，规模够跑出有意义的统计。

---

## 14. 造数据 pipeline 完整拆解（源码级）

### 14.1 全景

```
阶段 0: 服务与配置
  SAM3 感知服务 (:8114) + YAML 任务配置 + robosuite/MuJoCo (EGL) + GPT-5.4 via OpenRouter
    ↓
阶段 1: 基础轨迹采集 (collect_release.py)
  随机化场景 → 逐 turn 存 checkpoint → 教师跑 perception-action loop
  产出: trajectories/*.json + checkpoints/trial_NNNN_turnK.pkl
  只有 success_1 且 quality.eligible 的轨迹自动进finetune_data
    ↓
阶段 2: 扰动分支采集 (collect_branches.py + branch.py)
  从成功轨迹 checkpoint 出发 → 注入失败 → 教师观察并恢复 → 只保留成功恢复
    ↓
阶段 3: 确定性过滤 (filter_trajectories.py)
  18 项检查 → 只写 acceptance manifest，不改数据 →⚠️ 人工目视复核仍需自己做
    ↓
阶段 4: 格式转换 (convert_to_native.py)
  ShareGPT → Qwen3.5 native (reasoning_content + tool_calls)
    ↓
阶段 5: SFT (run_sft_full.sh) → 可选 GRPO (run_grpo_full.sh)
```

### 14.2 阶段 0：服务

```bash
export MUJOCO_GL=egl   # 无显示器服务器必须设
.venv-sam3/bin/python -m guava.scripts.sam3_server --port 8114 --device cuda &
export OPENROUTER_API_KEY=...
```

感知是 harness 入口：`get_position` / `get_position_and_size` 的位置估计都来自 SAM3 点云分割。**SAM3 跑不起来整条 pipeline 归零。**

### 14.3 阶段 1：基础轨迹

```bash
.venv-eval/bin/python -m guava.scripts.collect_release \
  --task can_in_bin --trials 1 --seed 42 --max-turns 25 \
  --output data/collect/can_in_bin
```

每 turn 存两类东西 **[已验证]**：

| 产物 | 内容 | 用途 |
|---|---|---|
| `trajectories/trial_NNNN_turnK.json` | ShareGPT 对话：system / human(图像+指令) / gpt(think+tool_call) / tool(结果文本+图像) | 直接可读的训练样本 |
| `checkpoints/trial_NNNN_turnK.pkl` | MuJoCo `xml` + `model_arrays` + `model_binary` + 相机/控制器状态 + `messages` + `tool_name`/`tool_args`/`grasped_object`/`gripper_fraction` | 分支采样的状态回滚点 |

checkpoint 的 `version` 必须是 2 且含 `snapshot`。`branch.py` 的 `validate_parent` 硬性拒绝 legacy：
> `Legacy checkpoint lacks camera, controller and exact history state. Use a verified version-2 parent; legacy warm replay is not collection-safe.`

**写入策略**：`trajectory.py` 的 `save_trajectory` 只把 `success and quality.eligible` 的记录 append 进合并的 `finetune_data.jsonl`，文件名带 `success_1` / `success_0` 标签。

随机化维度：物体位姿、相机视角、光照、初始位置（改 `--seed` 换整套初始化）。同时保存深度图供抓取规划器用。

### 14.4 阶段 2：扰动分支

```bash
.venv-eval/bin/python -m guava.scripts.collect_branches \
  --config configs/can_in_bin.yaml \
  --baseline_dir data/collect/can_in_bin \
  --output_dir data/branches/can_in_bin --max-branches 3 \
  --perturbations grasp_failure object_moved_align drop_during_transport
```

**自动保护逻辑** **[已验证]**（即使显式 `--trial_ids` 也拦得住）：
- 存在 `*_success_0.json` 的 trial → 跳过（从失败 run 分叉没意义）
- 同一 trial 有多个 JSON → 报错 `Ambiguous parent trial`
- 没找到轨迹 JSON → 跳过
- 从 checkpoint 目录自动发现 trial id（匹配 `trial_(\d+)_turn\d+\.pkl`）

**7 种扰动的触发条件与实现** **[已验证]**：

| 扰动 | 触发动作 | 前置条件 | 实现 | 注入时机 |
|---|---|---|---|---|
| `grasp_failure` | `grasp` | 无 | 夹爪位姿随机位移 **0.03–0.06 m** | `pre_close` |
| `drop_during_transport` | `move` `align` `rotate` `home_pose` | `gripper_fraction < 0.9` 且握着物体 | 被抓物位移 **0.03–0.06 m** | `pre` |
| `object_moved_align` | `align` | 无 | 目标物位移 **0.07–0.14 m** | `post` |
| `wrong_object` | `grasp` `align` `get_position` `get_position_and_size` | 物体词表 > 1 | target 参数换成另一物体 | `pre` |
| `wrong_approach_side` | `align` | 当前 position ∈ left/right/front/back | 换另一 approach side | `pre` |
| `wrong_orientation` | `rotate` | 无 | `angle_deg` 加 **±30–90°** | `pre` |
| `fresh_start` | 所有状态改变类动作 | `turn_idx > 1` | 无扰动，从中间状态**清空历史**重启 | `post` |

实现细节：
- **位移是极坐标随机**：角度 `U(0, 2π)`、幅值 `U(lo, hi)`
- **参数替换保留原始 key**：`wrong_object` 检测 checkpoint 里用的是 `target_name` 还是 `target`/`object_name`
- **别名解析容错**：LLM 可能只说别名的一个词（yaml 里 `brown loaf: bread`，模型说 `loaf`），**只在无歧义时**替换
- `fresh_start` 与 `--pass_history true` 互斥，会 `SystemExit` 并提示正确命令
- 被保留的分支写入 `branch_metadata`：`{'perturbation_detail':..., 'executed_action':..., 'failure_observed': effect}`

**分支的关键收益**：`fresh_start` 让模型见到"任务执行到一半"的状态却不依赖之前的推理。论文 §2.2 明确说这是为了暴露模型于不同执行阶段。

### 14.5 阶段 3：确定性过滤

```bash
.venv-eval/bin/python scripts/filter_trajectories.py \
  data/collect/can_in_bin data/branches/can_in_bin \
  --output data/can-in-bin-filter.json
```

docstring 明确：*"Never edits reasoning, actions or labels. Writes an acceptance manifest, not a reconstructed training dataset."*

**硬性error（直接 reject）** **[已验证]**：

| 检查项 | 含义 |
|---|---|
| `invalid_tool_json` | 工具调用 JSON 无法解析 |
| `nonfinite_argument` | 参数含 NaN/Inf（递归检查嵌套 dict 与 list） |
| `gripper_width_outside_0_100` | 夹爪宽度越界（且拒绝 bool） |
| `conflicting_target_arguments` | 同时出现 `target_name`/`target`/`object_name` 中两个以上 |
| `action_count_outside_limit` | 动作数 > 30（默认）或为 0 |
| `empty_supervised_reasoning` | `<think></think>` 为空或缺失（且该 turn 未标 `loss: False`） |
| `missing_explicit_completion` | 末轮不是 `from: gpt`、不以 `Task complete.` 结尾、或残留 tool_call 标签 |
| `invalid_images` / `missing_image` | images 字段非 list、占位符数量不匹配、图片文件缺失 |
| `image_placeholder_mismatch` | `<image>` 占位符数 ≠ images 列表长度，且不允许为空 |
| `collector_quality_rejected` | 采集器自己标了 `quality.eligible = False` |
| `perturbation_not_observed` | 分支 `failure_observed` 为 False——扰动没真正生效 |
| `parent_hash_mismatch` | 父轨迹 sha256 与记录不符（provenance 被篡改） |

**warning（不拦，需人工看）**：`parent_unavailable_for_recheck`

**去重指纹**（不比较文件名或动作序列，而是完整监督内容 + 实际图片字节）：
```python
fingerprint = sha256(json.dumps({
    'system': record['system'], 'conversations': turns,
    'image_hashes': [sha256(open(img,'rb').read()) for img in images],
}, sort_keys=True))
```
→ 换文件名、换路径的同一批图仍被识别为重复。

**⚠️ 人工目视复核仍必需**：论文 §2.2 四步是「仿真器成功谓词给初始标签 → 自动一致性检查 → 人工目视复核 → 有证据的修正、无解的剔除」。脚本只承担第二步和部分第三步。

### 14.6 阶段 4：转Qwen3.5 原生格式

验收记录先手工拼成 `data/MY_DATASET/finetune_data.jsonl`，然后：
```bash
.venv-eval/bin/python scripts/convert_to_native.py MY_DATASET
# 读 data/MY_DATASET/finetune_data.jsonl → 写 finetune_data_native.jsonl
```

转换做的事 **[已验证]**：
1. 用 `configs/prompts/sft_v13b_short.txt` 作为 system prompt——与 `guava.inference.prompts` **同一份来源**，保证训练与部署 byte-for-byte 一致
2. `<think>...</think>` → `reasoning_content`；`<​tool_call>{...}</​tool_call>` → `tool_calls`（function call 格式）
3. `Task complete.` / `Task failed.` 作为终轮进 `content`
4. **每轮恰好一个 tool_call**，多一个就报错
5. 工具签名走 `guava.tools.model_contract.tools_schema()`，与采集和 rollout 执行完全一致
6. 图像按 `<image>` 占位符顺序用游标一一绑定
7. 保留 `loss` 字段（turn 级 loss 掩码）
8. 图片路径**保持不动**

**最重要的拒绝规则** **[已验证]**：
```python
if metadata['runtime']['coordinate_frame'] != 'table_aligned':
    raise ValueError("Only newly collected table_aligned records are supported; "
                     "missing/base frame is rejected")
```
脚本注释：*"Base-frame/unknown-frame records are rejected, not relabeled or migrated."*
→ **坐标系不对的记录直接拒绝，不重标注不迁移。** 所以阶段 1 就不要混入旧坐标系数据。

### 14.7 阶段 5：SFT

论文超参 **[已验证]**：8×H100 80GB、bf16、**冻结 vision encoder 与 aligner**、global batch 32（2×8×grad accum 2）、image-token 上限 512、ZeRO-3、**3 epochs、lr 1e-5**、每 25 optimizer step 存 ckpt。

### 14.8 GRPO

在线 GRPO 需同时拉起 SAM3、多个仿真 worker、vLLM rollout server、6 卡全参训练器。发布脚本覆盖 shell game / set table / red objects in basket 三任务。

奖励：任务级二值稀疏奖励；超 16 turn 的成功轨迹每 turn 罚 0.025，上限 0.10（`GUAVA_LENGTH_PENALTY_FREE_TURNS` / `_PER_TURN` / `_MAX` 覆盖）。
超参：每 prompt 4 rollouts、KL 系数 0.04、lr 5e-6、有效 batch 12、3 epochs。

### 14.9 ⚠️ 规模坑（必读）

**`--max-branches` 默认是 1**，README 写明是 *"Explicit cap for bounded pilots"*。要做足 2,268 条规模**必须显式调大**，否则扰动分支样本严重不足——而扰动分支正是全文最强消融。

**目标规模换算** **[推断]**：2,268 条 ≈ 38% 为扰动分支。若 `--max-turns 25`，单成功 episode 约 20+ turns；按每 turn 一条监督样本估算，需约 100–150 个成功基础 episode 再乘分支系数。

**三件脚本不管、必须人做的事**：
1. 申请 SAM3 权重权限
2. 目视复核过滤后的轨迹
3. 拼装 `finetune_data.jsonl`（脚本只出 manifest，不组装数据集）

---

## 15. 环境搭建（复现基线，如需对照）

### 15.1 前置

Linux x86-64、Python 3.11、CUDA GPU、`git`、`uv`（验证版本 0.11.24）。
**需自行申请 [SAM3](https://huggingface.co/facebook/sam3) 权重访问权限。**

### 15.2 克隆

```bash
git clone --branch main https://github.com/hdacnw/guava-release.git
cd guava-release
git submodule update --init third_party/robosuite third_party/sam3
python3 scripts/setup_sam3_compat.py
python3 scripts/setup_sam3_compat.py --check
export MUJOCO_GL=egl
```

### 15.3 三套隔离环境（⚠️ 关键坑）

```bash
UV_PROJECT_ENVIRONMENT=.venv-eval  uv sync --locked --no-default-groups --group eval
UV_PROJECT_ENVIRONMENT=.venv-sam3  uv sync --locked --no-default-groups --group sam3
UV_PROJECT_ENVIRONMENT=.venv-serve uv sync --locked --no-default-groups --group serve
```

**README 明确警告**：
- SAM3 与 vLLM 需要不同 Torch 版本，**绝不能混**
- 不要用 `--all-groups`，不要 sync 多个 group 到一个环境
- 必须用显式环境路径；裸 `uv sync` 会写到 `.venv`
- **sync 已有环境会移除不需要的包**，要保留就换新路径

第四套（训练用，ms-swift + DeepSpeed + vLLM + FlashAttention 需另一套 Torch）：
```bash
uv venv .venv-train --python 3.11
uv pip install --python .venv-train torch==2.11.0
uv pip install --python .venv-train --no-build-isolation -r requirements-train.txt
```

依赖组内容（`pyproject.toml`）**[已验证]**：
- eval：`mujoco==3.6.0`、`robosuite`(fork)、`viser`、`opencv-python==4.11.0.86`、`gymnasium>=1.2.3`、`pybullet>=3.2.7`
- sam3：`sam3`、`torch==2.9.1`、`torchvision==0.24.1`
- serve：`vllm==0.29.0`、`torch==2.13.0+cu130`、`cuda-toolkit[nvcc,cccl]==13.0.3.0`

本地 vLLM 需宿主 C++ 编译器（`build-essential`）。端口 **8000**（vLLM）与**8114**（SAM3）需空闲，或用 `--external-servers`。

### 15.4 评测命令参考

```bash
# dry-run（零成本，不起服务不调API）
.venv-eval/bin/python -m guava.inference.run_study \
  --models openai/gpt-5.4 --tasks can_in_bin --episodes 1 \
  --output runs/gpt-can-in-bin --dry-run

# 官方权重benchmark
.venv-eval/bin/python -m guava.inference.run_study \
  --provider local --models AIcell/guava-v13b-qwen3.5-4b \
  --episodes 30 --seed 42 --output runs/benchmark

# 自建 checkpoint
.venv-eval/bin/python -m guava.inference.run_study \
  --provider local --models /abs/path/to/checkpoint --prompt-profile sft \
  --tasks can_in_bin --episodes 1 --output runs/custom-checkpoint
```

模型 provider 选择：`--provider openai --models gpt-5.4` / `--provider local --models Qwen/Qwen3.5-4B` / `--provider local --models AIcell/guava-v13b-qwen3.5-4b`
prompt profile：`sft`（短 SFT prompt）/ `long`（长数据采集 prompt）

### 15.5 训练命令

```bash
DATASET=/abs/path/to/training.jsonl MODEL_PATH=Qwen/Qwen3.5-4B \
OUTPUT_DIR=runs/guava-sft ./scripts/run_sft_full.sh

CHECKPOINT=/abs/path/to/sft-checkpoint NUM_GENERATIONS=8 MAX_STEPS=50 \
SAVE_STEPS=25 ./scripts/run_grpo_full.sh
```

---

## 16. 官方权重与数据的可用性

| 项目 | 状态 |
|---|---|
| `AIcell/guava-v13b-qwen3.5-4b` | ✅ 公开（HF），Qwen3.5-VL 4B，BF16，8.47 GiB |
| 训练数据 `AIcell/guava-v13b` | ❌ **私有**，无法下载 |
| 真机部署代码 | ❌ **不在仓库里** |
| GraspGen（可选抓取规划器） | 需另装 `third_party/GraspGen` + 权重 + 服务 |

**⚠️ 官方权重的三个已知问题** **[已验证，HF 模型卡]**：
1. **该 checkpoint 未经评测** —— 模型卡原文"No evaluation results. No success rates, no held-out scores."
2. **数据集无 held-out split** —— checkpoint 是 step 213，未按验证指标选择
3. **训练数据有未解决的物理间隙问题** —— `05-24__push_cereal__trial_0308`

**其他注意事项**：
- 该模型要求 `transformers 5.8.1`（model_type `qwen3_5`），旧版本识别不了这个架构
- 训练数据 episode 最多含 **30 张图**
- **坐标已table-aligned（桌面 z=0），不要二次做桌面高度归一化**
- 数据覆盖 16 个任务：apple_juice_order, bread_near_lemon, can_in_bin, close_drawer, cube_stack, cube_under_cup, hotdog_near_donut, milk_near_cup, open_drawer, pick_up_orange, push_basket, push_cereal, red_objects_in_basket, remove_cube_from_tray, shell_game, tomato_in_bowl

**→ 官方权重不能直接用于我们的 Piper + 新任务场景**（观测分布变了：相机视角、工作空间、夹爪外观都不同）。但 **prompt、harness 接口、system prompt 全部可复用**。

---

## 17. 执行者待办清单

### 阶段 A：环境与基线（先确认原项目能跑）
- [ ] 申请 SAM3 权重权限（阻塞项，最先做）
- [ ] clone + submodule + `setup_sam3_compat.py --check`
- [ ] 建三套隔离 venv，确认端口 8000/8114 空闲
- [ ] 跑官方权重 benchmark（15 task × 30 trials）确认 harness 无问题
- [ ] 跑 `Qwen/Qwen3.5-4B` 裸模型基线

### 阶段 B：Piper 接入
- [ ] **查 AgileX 官方 datasheet 确认臂展与工作空间**（我给的355mm 不可信）
- [ ] 找/验证 Piper 的 MuJoCo 模型质量
- [ ] 替换 Panda → Piper，重调 OSC/IK
- [ ] 定义夹爪宽度语义映射（原0–100 整数 → Piper 毫米行程），**同步改 `filter_trajectories.py` 的 `gripper_width_outside_0_100` 检查**
- [ ] 重标定 `align` 的 clearance 三档
- [ ] 重标 `motion_speed`
- [ ] 验证三个基础工具稳定执行：`home_pose` / `move` / `align`
- [ ] 验证一次完整抓取

### 阶段 C：任务设计（等B 完成后）
- [ ] 确定 Piper 桌面尺寸与缩放策略（建议"物体不变、桌子变小"）
- [ ] 设计 4–6 个任务：2 seen + 2 unseen + 2 扰动友好
- [ ] 每个任务实现：`_load_model` / `_setup_references` / `_reset_internal` / `score_state` / `_check_success`
- [ ] 配套 YAML（重点：`object_aliases` 覆盖所有 LLM 可能说法）
- [ ] 登记进 `task_catalog.py`（**确保不在 `BENCHMARK_TASKS` 里**）
- [ ] 验证每个任务都能产出至少一条成功轨迹

### 阶段 D：数据采集与训练
- [ ] 采集基础轨迹（注意 `--max-branches` 要显式调大）
- [ ] 采集扰动分支
- [ ] 过滤 + **人工目视复核**
- [ ] 转 native 格式（确认 `table_aligned`）
- [ ] SFT（单卡可用gradient accumulation 缩小 batch 做小规模验证）
- [ ] 评测：**同配置三条基线**（裸模型 / SFT / GPT-5.4）
- [ ] GRPO（可选，只在难任务上）

### 阶段 E：真机部署
- [ ] 实现 harness 工具的真机 backend：`get_position`（点云或标定）、`grasp`（抓取规划器）、`align`/`move`/`rotate`（IK + 插值）、`close_gripper`/`release`/`home_pose`
- [ ] 为每个自定义任务设计真机复现方案（物体、标定、摆放）
- [ ] 测 sim-to-real 成功率差（**这是我们补的独立贡献**）

### 阶段 F：额外贡献（论文没做）
- [ ] scale-generalization 消融：训练用小物体，测试换中等物体
- [ ] 量化同尺度下的 sim→real 差值

---

## 18. 关键风险清单

| 风险 | 等级 | 说明 | 缓解 |
|---|---|---|---|
| SAM3 权限申请不下来 | 高 | 阻塞整条 pipeline | 最先申请 |
| 三/四套 venv 混装 | 高 | README 明确警告，Torch 版本冲突 | 严格用显式路径，不 `--all-groups` |
| Piper 臂展与桌面尺寸不匹配 | 高 | 原任务布局放不下 | 先查datasheet，再定缩放策略 |
| 6-DoF + 平行夹爪控制差异 | 中 | OSC 需重调，精度特性不同 | 阶段 B 单独验证 |
| 缩放后绝对数字不可比 | 中 | 会被审稿人抓 | 报告同尺度相对增益 |
| 长时序任务掉分过多 | 中 | 可能掉到 40–60% | 动作数控制 6–12 步 |
| 官方权重不能直接用 | 中 | 观测分布变了 | 重采数据；prompt/接口可复用 |
| 真机 success 判定标准缺失 | 中 | 论文未给 | 自己定（AprilTag/人工标注）并写清楚 |
| 小物体物理不稳定 | 低 | 穿透/抖动 | 调 timestep / solver iterations |
| `--max-branches` 默认 1 | 低 | 扰动样本不足 | 显式调大 |

---

## 19. 引用

```bibtex
@misc{liu2026guava,
  title={Guava: Distilling Frontier VLMs into a Compact Agent through a Robotic Manipulation Harness},
  author={Haowen Liu and Xirui Li and Shaoxiong Yao and Peng Shi and Tianyi Zhou and Jia-Bin Huang and Furong Huang and Jiayuan Mao},
  year={2026}, eprint={2606.18363}, archivePrefix={arXiv}, primaryClass={cs.RO},
  url={https://arxiv.org/abs/2606.18363}
}
```

**关键链接**
- 项目页：https://guava-harness.github.io/
- 论文：https://arxiv.org/abs/2606.18363（v2/v3）
- 代码：https://github.com/hdacnw/guava-release
- 官方权重：https://huggingface.co/AIcell/guava-v13b-qwen3.5-4b
- robosuite fork：https://github.com/hdacnw/robosuite
- GraspGen：https://github.com/NVlabs/GraspGen
- SAM3：https://huggingface.co/facebook/sam3
