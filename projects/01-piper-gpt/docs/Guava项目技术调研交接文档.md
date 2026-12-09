# Guava 项目技术调研交接文档

> **文档用途**：项目执行者交接材料。覆盖对 `hdacnw/guava-release` 仓库与原始论文（arXiv 2606.18363）的完整技术调研结论，以及"迁移到 Piper 真机"的可行性分析与落地路线。
>
> **调研方式**：直接读取仓库源码（非仅 README）+ 论文原文（arXiv HTML 全文）+ 官方项目页 + RoboDojo 论文与榜单。
>
> **日期**：2026-10-11

---

## 0. 结论速览（先读这段）

| # | 问题 | 结论 |
|---|---|---|
| 1 | Guava 生成轨迹用什么数据集？ | **不用数据集**。自己跑 MuJoCo + robosuite 仿真现场造数据，teacher 是 GPT-5.4 |
| 2 | 换成 RoboDojo 生成轨迹可行吗？ | 技术上可行，但属于**换环境底座**（MuJoCo → Isaac Sim），需重写整个仿真层 |
| 3 | Guava 仿真和真机夹爪一样吗？ | **基本一样**（Panda ↔ FR3 同为 Franka Hand），这是它零样本迁移的前提 |
| 4 | 换成 Piper 夹爪影响大吗？ | **很大**。夹爪差异是 sim-to-real 最大缺口，需重新标定 3 处 |
| 5 | RoboDojo 用 Piper 吗？ | 仿真用 **ARX X5**，真机三平台（ARX X5 / Piper / Piper X）。仿真≠真机构型 |
| 6 | Guava 单臂还是双臂？几个相机？ | **单臂 + 1 个相机** |
| 7 | 15 个任务只把 Panda 改成 Piper 可行吗？ | **不可行**。会立刻崩，且还有 6 处非任务文件的硬编码要改 |
| 8 | 官方给了自定义任务的办法吗？ | 任务**有机制无文档**；机器人**有官方校验脚本** |
| 9 | 仿真和真机任务一样吗？ | **不一样**。是"同技能、换物体"的类比任务 |
| 10 | 真机有任务文件吗？ | **没有**。真机代码完全未开源，只有 instruction 文本 |

**给执行者的一句话**：Guava 的价值在于它的**harness 抽象层设计**（语义工具 + 单步重规划 + 多模态反馈），这部分可以复用；但**它整套仿真实现绑死在 robosuite/MuJoCo/Panda 上**，换成 Piper 真机需要新写机器人模型、重做标定、自建真机任务体系。工作量集中在"环境适配 + 标定"，不在"任务文件"。

---

## 1. Guava 是什么

**论文**：Guava: Distilling Frontier VLMs into a Compact Agent through a Robotic Manipulation Harness（arXiv 2606.18363）
**仓库**：https://github.com/hdacnw/guava-release
**模型**：https://huggingface.co/AIcell/guava-v13b-qwen3.5-4b

### 1.1 核心思路

把前沿 VLM 的工具调用能力蒸馏到小模型，通过一个**共享的 manipulation harness**（操作框架）。teacher 和 student 用**完全相同的观测、工具、执行反馈接口**。

```
teacher: GPT-5.4  ── 在仿真里跑 → 2,268 条轨迹（含 714 条扰动恢复分支）
                                    ↓ SFT
student: Qwen3.5-4B ────────────→ Guava-4B
```

### 1.2 关键结果

| 评测 | GPT-5.4 | Qwen3.5-4B（基座） | Guava-4B |
|---|---:|---:|---:|
| 仿真成功率 | 90.4% | 22.2% | **87.1%** |
| 真机成功率（零真机微调） | 93.3% | 28.9% | **90.0%** |

推理效率（单张 RTX 5090）：

| 指标 | GPT-5.4 API | Guava-4B |
|---|---:|---:|
| 平均模型调用延迟 | 4.168 s | **0.587 s**（↓7.10×） |
| 每 episode 生成 token | 2,389 | **795**（↓66.7%） |

### 1.3 harness 的三大设计原则

1. **单步重规划（Single-action replanning）**：观测 → 推理 → 执行**一个**动作 → 用返回的反馈决定下一步。ReAct 风格闭环。
2. **语义动作抽象（Semantic action tools）**：模型调用的是 `grasp` / `align` / `move` / `rotate` / `release` / `home_pose` 这类**物体引用式**工具，不输出关节角。
3. **多模态反馈（Multimodal feedback）**：RGB 图像 + 夹爪数值状态 + 工具返回文本。

论文消融（7 任务 × 15 trials）证明这三者缺一不可：

| 配置 | GPT-5.4 | Qwen3.5-4B |
|---|---:|---:|
| **完整 harness** | **88.6** | **22.9** |
| 仅图像 | 56.2 | 3.8 |
| 图像 + 夹爪状态 | 77.1 | 10.5 |
| 低层工具（直接给末端位姿 + 夹爪宽度） | 73.3 | 4.8 |
| 多动作重规划 | 82.9 | 13.3 |

> **要点**：把语义工具换成低层控制，GPT-5.4 掉 15 个点，小模型掉 18 个点。**语义抽象层是性能来源，不是包装。**

### 1.4 模型看不到的东西

| 项 | 说明 |
|---|---|
| 深度图 | 只给工具内部用（SAM3 分割 + 深度提升点云），**不暴露给模型** |
| 物体几何 | 感知工具（`get_position` / `get_position_and_size`）返回质心和尺寸，模型不直接做几何推理 |
| 关节角 | 模型不输出，harness 内部 IK 求解 |
| 坐标系换算 | 模型面向 table-aligned 坐标系，工具自动转 robot-base |

---

## 2. 轨迹生成的数据来源（问题一）

### 2.1 结论：它是"自造数据"，不是"用数据集"

仓库里**没有任何** DexYCB / OakInk / RoboTwin / RoboDojo 这类轨迹数据集的读取代码。`configs/*.yaml` 里**没有一条 `dataset_path` 字段**。

轨迹生成 = 在随机化的 MuJoCo 场景里，让 GPT-5.4 通过 harness **单步闭环**操作 Panda 机械臂，把每步的"推理 + 工具调用"存成 SFT 数据。

### 2.2 数据生成流程

```
随机化场景（seed 控制物体位置/颜色/光照）
   └─> GPT-5.4 看 RGB + 文字反馈
        └─> 输出思维链 + 一次语义工具调用
             └─> harness 把语义工具翻译成 8 维关节动作
                  └─> MuJoCo 步进 → 渲染新图 + 夹爪数值 + 工具返回文本
                       └─> 作为下一轮 observation 回灌（单步重规划）
```

### 2.3 数据规模与构成

| 项 | 值 |
|---|---|
| 总轨迹数 | 2,268 |
| 其中扰动恢复分支 | 714 |
| 扰动类型 | `grasp_failure`、`wrong_object`、`drop_during_transport`、`object_moved_align`、`wrong_approach_side`、`wrong_orientation` |
| 任务划分 | 15 个 benchmark 任务，其中 7 个兼作训练任务 |

| 任务分类 | 数量 | 说明 |
|---|---|---|
| Seen（训练过） | 7 | 同技能、不同场景配置 |
| Unseen（未训练） | 8 | 新物体 / 新指令 / 新长程组合 |

扰动分支的消融价值（论文 Finding 3）：

| 训练集 | 未见任务成功率 | 整体成功率 |
|---|---:|---:|
| 含扰动分支 | **90.8%** | **87.1%** |
| 不含扰动（等量基础轨迹） | 77.1% | 79.3% |

> **要点**：扰动恢复数据让未见任务成功率提升 **13.7 个点**。这是 Guava 最值得借鉴的一点。

### 2.4 数据清洗

- 规则过滤：剔除畸形/非法工具参数、超出最大工具调用数的轨迹
- Agent 巡检：检查推理标注与指令/工具调用/执行反馈的一致性（含坐标措辞、释放后运动假设等）
- 人工复核：agent 无法可靠判定时介入
- **未解决的 episode 直接排除**

---

## 3. 仿真环境技术栈清单

| 层 | 实际用的东西 | 证据 |
|---|---|---|
| 物理仿真 | **MuJoCo 3.6.0**（`MUJOCO_GL=egl` 无头渲染） | `pyproject.toml` eval 组；`guava/sim/env.py` 首行 |
| 机器人环境 | **robosuite，作者 fork 版**（`hdacnw/robosuite`，git submodule + editable） | `.gitmodules`；`[tool.uv.sources]` |
| 机器人本体 | **Franka Panda**，7-DOF 单臂 | 15 个任务文件全部 `robots=["Panda"]` |
| 夹爪 | **Panda 标配 Franka Hand**（平行二指） | `env.py` 中 `gripper0_right_eef` |
| 场景资产 | robosuite 内置：`TableArena`、`CanObject`、`Bin`、`UniformRandomSampler` | `guava/sim/tasks/can_in_bin.py` |
| 感知 | **SAM3**（分割服务，可回退 GT） | `guava/perception/sam3.py` |
| 抓取 | **PCA 顶抓**（默认，纯几何无服务）/ GraspGen 6-DOF（可选） | `config.grasp: pca \| graspgen` |
| IK | **PyBullet**，加载 `franka_panda/panda.urdf` | `guava/robot/ik/ik_pose.py` |
| 动作空间 | **8 维** `[joints(7), gripper(1)]`，关节位置控制 | `env.py:build_action()` |
| 相机 | **1 个**，512×512，`frontview`（`shell_game` 用 `sideview`） | `configs/*.yaml`；`guava/sim/camera.py` |
| 坐标系 | 模型面向 **table-aligned**（桌面 z=0，x/y 对齐基座）；工具内部用 **robot-base** | `guava/tools/coordinate_frame.py` |
| 控制器 | `panda_joint_ctrl.json`（JOINT_POSITION，7 关节 + GRIP） | `guava/sim/controllers/` |

### 3.1 15 个任务清单

| 任务 ID | 任务描述 | turn 上限 |
|---|---|---:|
| `can_in_bin` | Place the can in the box | 25 |
| `apple_juice_order` | Arrange apple and juice bottle by increasing size, left to right | 25 |
| `apple_juice_reverse_order` | 同上，递减方向 | 25 |
| `remove_cube_from_tray` | Remove the cube from the tray | 25 |
| `push_basket` | Push the basket left or right | 25 |
| `close_drawer` | Close the drawer | 25 |
| `pick_up_carrot` | Pick up the carrot | 25 |
| `tomato_near_potato` | Move the tomato nearer the potato | 25 |
| `lemon_in_bin` | Place the lemon in the bin | 25 |
| `push_pot` | Push the pot left or right | 25 |
| `cube_stack_reverse` | Stack the green cube on the red cube | 25 |
| `bin_and_tray_simple` | Put food in the bin and utensils on the tray | 30 |
| `set_table` | Set the table | 30 |
| `shell_game` | Retrieve and lift the hidden cube | 30 |
| `red_objects_in_basket` | Place all red objects in the basket | 30 |

---

## 4. 夹爪问题（问题二 + 问题三）

### 4.1 Guava 仿真 vs 真机：基本一致

**真机配置（论文 §3.1 原文）**：

> "for real-world experiments, we deploy on a **Franka Research 3** robot arm with a **calibrated** Intel **RealSense D435** RGB-D camera"

**论文全文关于标定只有 "calibrated" 这一个词**——没有任何标定方法细节。

| | 仿真 | 真机 | 是否一致 |
|---|---|---|---|
| 机械臂 | Franka **Panda**（robosuite） | Franka **Research 3** | 同厂同系列，结构基本一致 |
| 夹爪 | Panda 标配 **Franka Hand** | FR3 标配 **同款 Franka Hand** | **基本一致** ✅ |
| 相机 | MuJoCo offscreen 渲染 512×512 | RealSense **D435**（物理相机） | ❌ 不一致（做了标定） |
| 物体 | robosuite 内置资产 | 真实物体 | ❌ 明显不同 |

> **论文中 `Panda` 出现 0 次**——型号只出现在开源代码里。论文把仿真环境写作 "custom benchmark in Mujoco"，刻意不提具体机型，因为 robosuite 的 Panda 与真机 FR3 在**夹爪和运动学上是对齐的**。

**这是它零样本迁移（90.0%，无需真机微调）的前提条件。** 如果夹爪不同，不可能达到这个数字。

论文唯一承认的差异是**控制器层面**：

> 抓箱子边缘时触发 controller abort（碰撞急停），"This controller-specific interruption was **not included in the simulation training data**."

——是碰撞/driver 行为未建模，不是夹爪本体不同。

#### 从代码反推它们实际做的标定

论文没写，但 `guava/tools/coordinate_frame.py` 暴露了做法：

```python
def measured_offset(env):
    """Simulator calibration, not a guessed or task-global constant."""
    base = env.base_wxyz_xyz()
    R = vtf.SO3(wxyz=base[:4]).as_matrix()
    if not np.allclose(R[:, 2], [0, 0, 1], atol=1e-6):
        raise ValueError('A z-only table translation requires an upright base frame.')
    return float(base[6] - env.rob.table_offset[2])   # 基座z - 桌面z
```

实质是三件事：**相机外参、TCP/法兰偏移（`tcp_offset` 默认 `[0,0,0]`）、桌面高度对齐（`model_z_offset`）**。

⚠️ **注意那个 assert**：它硬性假设"基座 z 轴竖直 + x/y 平行桌面"。这是 Piper 上最可能踩雷的地方（见 §7）。

### 4.2 Piper 夹爪对比

| 项 | Guava（Franka Hand） | Piper 夹爪 |
|---|---|---|
| 开合行程 | 全开约 80 mm（单指约 40 mm） | **0–70 mm**（单指约 35 mm） |
| 夹持力 | Panda 默认（未显式建模） | 额定 **40 N** / 最大 **50 N** |
| 精度 | — | ±0.5 mm |
| 通信 | MuJoCo 关节位置 | **CAN**，集成控制器，自带力控 |
| 指面材质 | 无（刚体接触） | **橡胶** |

来源：AgileX PiPER 官方手册规格。

### 4.3 迁移到 Piper 必须重标的 3 处夹爪参数

Guava 的抓取判据不是"力"也不是"接触检测"，而是**手指关节位置的堵转阈值**：

```python
# guava/robot/arm.py
# Tuned for Panda: fully-closed ≈ 0.001 m per finger;
#                  thinnest realistic grasp ≈ 0.0025 m
_MIN_GRASP_QPOS = 0.0015

if (abs(current - prev) < cfg.grasp_stall_delta      # 手指不再动
    and current > _MIN_GRASP_QPOS                    # 但未到全闭
    and abs(current - start_qpos) > cfg.grasp_stall_delta):
    return "grasped"
```

| 优先级 | 改动 | 说明 |
|---|---|---|
| **P0** | `_MIN_GRASP_QPOS = 0.0015` | Panda 专用标定，Piper 编码器分辨率/传动比不同 → 会误判"夹住了"/"反复报 closed" |
| **P0** | `gripper_width()` 里的 `gripper_qpos() * 2.0` | 硬编码"单指 × 2 = 开合"，Piper 映射不同 → **模型观测错误，策略直接崩** |
| **P0** | `align_down()` 里的"垂直向下"四元数 | 按 Panda 夹爪坐标系写死，Piper 法兰系不同 → 抓取朝向全错 |

```python
# 问题代码 1：单指×2 假设
def gripper_width(self) -> float:
    return float(self.env.gripper_qpos() * 2.0)

# 问题代码 2：Panda 坐标系写死的垂直朝下
def align_down(self) -> str:
    straight_down = np.array([0.0, np.cos(yaw/2), np.sin(yaw/2), 0.0])
```

**建议**：直接用 AgileX 官方 `piper_description`（含夹爪关节行程定义）替换 robosuite 里的夹爪模型，比手调参数可靠。

**好消息**：模型侧、SFT 数据格式、工具 schema **都不用改**——模型只调 `grasp()` / `release()` 语义工具，具体开合由 harness 内部 `_gripper_fraction` 循环渐进控制（每次 ±0.05）。改动**全部集中在 `guava/robot/arm.py` 的夹爪方法和 `config.py` 的阈值参数**。

---

## 5. RoboDojo 对比（问题四）

**论文**：arXiv 2607.04434（MMLab@HKU、UC Berkeley、清华、北大、MIT 等联合）
**网站**：https://robodojo-benchmark.com/

### 5.1 官方配置

| | RoboDojo |
|---|---|
| 仿真任务 | **42 个**（Isaac Sim + Isaac Lab） |
| 仿真本体 | **ARX X5 双臂**（臂基座间距 0.6 m）——**不是 Piper** |
| 真机任务 | **18 个**，三套双臂平台各 6 个 |
| 真机平台 | **ARX X5 / Piper / Piper X** |
| 相机 | **2× Gemini 305（腕部）+ 1× Gemini 335L（头部）**，640×480 |
| 训练数据 | 3,500 轨迹 / 1,859,602 帧 / 25 Hz（+100 条强域随机 DLC） |
| 动作空间 | 末端位姿 + 夹爪状态 + 关节位置 |

**Piper 平台的 6 个真机任务**：

```
fill_pen_holder
put_objects_into_basket
stack_and_cover_blocks
stack_bowls
stand_up_bottles
insert_charger
```

### 5.2 真机榜单（关键数据）

| 模型 | ARX X5 | **Piper** | Piper X | 全部 18 任务 |
|---|---:|---:|---:|---:|
| π0.5 | 13.3 | **21.7** | 3.3 | **12.8** |
| InternVLA-A1 | 3.3 | 18.3 | 0 | 7.2 |
| GalaxeaVLA | 0 | 13.3 | 0 | 4.4 |
| Xiaomi-Robotics-0 | 8.3 | 3.3 | 0 | 3.9 |
| X-VLA | 1.7 | 8.3 | 0 | 3.3 |
| **人类遥操作** | 100 | 100 | 100 | 100 |

### 5.3 对 Piper 项目的三条关键启示

1. **仿真（ARX）≠ 真机（Piper），但仍能迁移** —— π0.5 在 Piper 上 21.7%，**反而高于仿真同构的 ARX X5（13.3%）**。说明"仿真用 A、真机用 B"这个错配**并不致命**，抽象层（末端位姿 + 夹爪状态）吸收了一部分本体差异。**这是积极信号。**
2. **但差异过大会归零** —— Piper X 上 9/10 个模型得 **0 分**。本体差异一旦超过阈值（运动学/视角差更多），收益直接归零。**这是警示。**
3. **分数天花板很低** —— 真机最高才 12.8%。**别拿"成功率不高"否定方案**；在 Piper 上接近 20% 已是 SOTA 水平。

### 5.4 Guava vs RoboDojo 根本分野

| | Guava | RoboDojo |
|---|---|---|
| 仿真本体 | Panda（MuJoCo/robosuite） | ARX X5（Isaac Sim） |
| 仿真夹爪 | Franka Hand | ARX 配套 |
| 真机夹爪 | FR3 同款 Franka Hand ✅ | 各平台原装 ❌ |
| sim→real 夹爪一致性 | **一致** → 90% 零样本 | **刻意不一致** → 最高 12.8% |
| 定位 | 验证 harness 迁移能力 | 暴露真实能力边界（"高考"） |

> **Guava 靠"仿真夹爪 = 真机夹爪"拿到 90%；RoboDojo 故意不保证一致，把最强模型压到 12.8%。**
> 你的 Piper 属于后一种处境：**夹爪不一致是绕不开的**。

---

## 6. 单臂/双臂、相机数量（问题五）

### 6.1 结论：Guava 是**单臂 + 1 个相机**

**单臂证据**：

```python
# guava/sim/tasks/can_in_bin.py
env = CanInBin(robots=["Panda"], ...)   # robosuite Panda = 单只 7-DOF 臂
```

- 控制器 `panda_joint_ctrl.json` 只定义 **`arms.right`**
- `env.py` 取夹爪用 `_ref_gripper_joint_pos_indexes['right']`（只读右臂）
- 动作维度 **8 维** = `[joints(7), gripper(1)]`

**1 个相机证据**：

| 项 | 值 |
|---|---|
| 数量 | **1**（模型每步只收到一张 RGB） |
| 分辨率 | 512×512 |
| 视角 | 14/15 任务 `frontview`；`shell_game` 用 `sideview` |

论文原文确认是**单张**：

> "the model receives an observation $o_t$ consisting of **an RGB image** and a proprioceptive summary containing the gripper's 6DoF pose and gripper width."

**一个容易误判的细节**：`camera_views` 字段是**列表**，`env.py` 逻辑是"每次 trial 从列表随机选一个"：

```python
if self.cfg.camera_views:
    cam_name = str(np.random.default_rng(cam_seed).choice(self.cfg.camera_views))
```

但**已发布的 15 个配置全是单元素列表**（`[frontview]` 或 `[sideview]`）。这是为"跨 trial 换视角"预留的机制，**不是多相机同时输入**。

### 6.2 与 RoboDojo 的差异（对你的意义）

| | Guava | RoboDojo |
|---|---|---|
| 臂 | **单臂** | **双臂** |
| 相机 | **1 个** | **3 个**（2 腕 + 1 头） |

**对你的影响**：

1. 你的 **Piper 是双臂**，与 Guava 的**单臂单相机**不同构。建议**先把双臂降级成单臂跑通**（一个臂 + 一个相机），再扩展。
2. **相机数量比机械臂更容易被忽略**。Guava 整套推理、prompt、`_refresh` 都假设"一张图"；RoboDojo 的模型吃三路图。**观测接口要分开设计。**
3. **好消息**：harness 抽象层不依赖相机数量——`capture()` 返回一张 `(H,W,3)` 数组，换成多路拼接或改成多图输入时，**工具层（`grasp`/`align`）不用动**。这是唯一"换本体不用重训模型"的缓冲带。

---

## 7. 换成 Piper 的可行性（问题六）

### 7.1 只改 `robots=["Panda"]` → `robots=["Piper"]`：**不可行**

**会立刻崩**。robosuite 用**类名字符串**做字典查找，无回退机制：

```python
# robosuite/models/robots/robot_model.py
REGISTERED_ROBOTS = {}

class RobotModelMeta(type):
    def __init__(cls, name, bases, classdict):
        if cls.__name__ not in ["RobotModel", "ManipulatorModel"]:
            register_robot(cls)          # ← 按类名自动注册

# robosuite/robots/robot.py:66
self.arms = REGISTERED_ROBOTS[robot_type].arms   # ← KeyError: 'Piper'
```

**fork 里已注册的机器人**（无 Piper）：

```
Panda, Sawyer, Baxter, Jaco, Kinova3, IIWA, UR5e, SpotArm, Tiago, GR1 系列, XArm7
```

### 7.2 即使注册了也不够：6 处硬编码

**关键：这些绝大多数不在任务文件里**，所以"任务文件其他不变"这个前提恰恰保证不了能跑。

| # | 位置 | 硬编码内容 | 不改的后果 |
|---|---|---|---|
| 1 | `guava/sim/env.py:88-89` | `body_name2id("fixed_mount0_base")`、`("gripper0_right_eef")` | Piper body 名不同 → `ValueError` |
| 2 | `guava/sim/env.py:142-145` | `build_action` 输出 **8 维** `[joints(7), gripper]` | 6 轴维度不匹配 |
| 3 | `guava/config.py:76-84` | `joint_lower/upper/rest/home_joints` 全 **7 个数**（Panda 规格） | IK 与限位全错 |
| 4 | `guava/sim/controllers/panda_joint_ctrl.json` | Panda 专用控制器 | 控制器加载失败 |
| 5 | `guava/robot/ik/ik_pose.py:50-55` | `franka_panda/panda.urdf`、`[:7]` | IK 用错 URDF |
| 6 | `guava/config.py:60` | `graspgen_franka_panda.yml` | 抓取规划错误 |

另外每个任务文件的 `_load_model` 都调 `robot_model.base_xpos_offset["table"]`——这是 RobotModel 的属性，**Piper 类必须提供**，否则连场景都搭不起来。

> **结论**：`robots=["Piper"]` 是**必要条件，远不是充分条件**。真实工作量在共享代码，不在 15 个任务文件。

### 7.3 省力中间方案（强烈建议）

fork 里**已有 6 轴已注册臂**：`UR5e`、`IIWA`、`XArm7`。

```python
# 先把这行换成已注册的 6 轴臂
robots=["UR5e"]     # 而不是 "Piper"
```

**这一步能一次性暴露上面全部 6 个硬编码点**，且不用先写 Piper 模型。等 harness 在 6 轴上跑通，再替换成 Piper，风险小得多。

### 7.4 自定义任务：机制清楚，但无文档

**三步**：

1. 在 `guava/sim/tasks/` 新建 `<task>.py`，写 `make_<task>(cfg)` 工厂，返回继承 `ManipulationEnv` 的类，实现 `_load_model` / `_setup_references` / `_reset_internal` / `_check_success`
2. 在 `guava/sim/tasks/__init__.py` 的 `TASKS` 字典注册
3. 在 `configs/` 加一份 `<task>.yaml`

（可选）在 `guava/task_catalog.py` 的 `TRAINING_TASKS` / `BENCHMARK_TASKS` 登记，否则会被 filter 脚本排除在 SFT 数据外。

⚠️ **README 没有章节讲这件事**。且 `sim/tasks/__init__.py` 开头注释写得很直白：

> "Only the 15 evaluation benchmark task factories are registered."

**官方只维护这 15 个，没打算让你顺手加。**

### 7.5 自定义机器人：robosuite 有官方校验脚本

fork 里带了 `robosuite/scripts/check_custom_robot_model.py`：

```bash
python -m robosuite.scripts.check_custom_robot_model --robot Piper
python -m robosuite.scripts.check_custom_robot_model --robot-xml-file piper/robot.xml
```

它检查：

- XML 关节命名是否符合约定（`torso`/`head`/`leg`/`gripper`/`base` 前缀；无前缀的算 arm 关节）
- **arm 关节顺序**：右臂在前、左臂在后（顺序错会 warn）
- 必须有 `robot0_{eef_name}` 挂载 body，缺了直接 `exit(1)`
- ⚠️ 明确声明**不检查**"电机顺序是否与关节顺序一致"

### 7.6 Piper RobotModel 类模板

照 Panda 类写即可（`robosuite/models/robots/manipulators/panda_robot.py`）：

```python
class Panda(ManipulatorModel):
    arms = ["right"]

    def __init__(self, idn=0):
        super().__init__(xml_path_completion("robots/panda/robot.xml"), idn=idn)
        self.set_joint_attribute(attrib="damping", values=np.array((...)))

    @property
    def default_base(self):              return "RethinkMount"
    @property
    def default_gripper(self):           return {"right": "PandaGripper"}
    @property
    def default_controller_config(self): return {"right": "default_panda"}
    @property
    def init_qpos(self):                 return np.array([...])   # 7 个
    @property
    def base_xpos_offset(self):
        return {"bins": (-0.5, -0.1, 0),
                "empty": (-0.6, 0, 0),
                "table": lambda table_length: (-0.16 - table_length/2, 0, 0)}
    @property
    def top_offset(self):                return np.array((0, 0, 1.0))
    @property
    def _horizontal_radius(self):        return 0.5
    @property
    def arm_type(self):                  return "single"
```

**Piper 必需属性**：`arms` / `default_base` / `default_gripper` / `default_controller_config` / `init_qpos` / `base_xpos_offset` / `top_offset` / `_horizontal_radius` / `arm_type`。

---

## 8. 真机标定流程（问题七）

### 8.1 论文是怎么做的

**论文对"标定"几乎没写，只有 "calibrated" 一个词。**

全文唯一描述：

> "for real-world experiments, we deploy on a Franka Research 3 robot arm with a **calibrated** Intel RealSense D435 RGB-D camera"

附录里专门有 "Sim2Real Transfer" 一节，但**不谈标定**，只讲"为什么能迁移"：

> "One possible contributing factor is that **agentic formulation separates high-level semantic planning from low-level perception and control**, allowing for effective sim2real transfer."

——论文把标定的责任推给了**框架设计**：真正让 sim2real 成立的不是精密标定，而是**抽象分层**。相机外参、TCP 偏移、点云配准全被 harness 内部消化。

实际做法（从 `coordinate_frame.py` 反推）已在 §4.1 说明。

### 8.2 Piper 标定完整流程

**关键差异**：Piper 底座未必"正装、z 轴竖直、与桌面轴对齐"。`measured_offset()` 里那个 assert 可能直接抛异常。

```
阶段1  相机内参 ──────► K, 畸变系数
                          │
阶段2  手眼标定 ──────► T_cam2base ★（论文只说"calibrated"，你需要真做）
                          │
阶段3  TCP/夹爪偏移 ──► tcp_offset, 夹爪中心坐标系
                          │
阶段4  桌面/基座对齐 ─► model_z_offset ⚠️ Piper 可能不满足 z-only 假设
                          │
阶段5  夹爪参数标定 ──► _MIN_GRASP_QPOS, width 映射, align_down 四元数
                          │
阶段6  端到端验证 ────► 点测残差<5mm + grasp 报 grasped + 目视对齐
```

#### 阶段 0：环境准备

1. 装 `piper_description`（AgileX 官方 URDF）+ 相机 SDK
2. 确认 URDF 含**夹爪关节行程定义**（夹爪标定的基础）

#### 阶段 1：相机内参标定

- 标准棋盘格/圆点标定板，`cv2.calibrateCamera` 得 K、畸变系数
- 若沿用 D435，可直接读出厂内参，但**建议重标**（尤其深度）
- ⚠️ D435 是 RGB-D，深度内参与 RGB 不同，需**分别标定 + 对齐深度到彩色系**

#### 阶段 2：手眼标定（相机 → 机器人基座）★最关键

论文那句 "calibrated" 的实体。按相机安装方式选 **eye-to-eye**（相机固定支架，推荐）或 **eye-in-hand**（相机装法兰）。

用 `cv2.calibrateHandEye`：

1. 标定板固定在工作台不动
2. 控制 Piper 走 **15~20 个位姿**（**姿态要有充分旋转多样性，别只平移**）
3. 每个位姿记录：`T_base2gripper`（Piper SDK 读末端位姿）+ 标定板在相机系位姿（`solvePnP`）
4. 求解得 `T_cam2base`（eye-to-eye）
5. **验证**：把标定板移到新位置，用 `T_cam2base` 反算基座系坐标，与实测比对，**残差应 < 3~5 mm**

```python
R_cam2gripper, t_cam2gripper = cv2.calibrateHandEye(
    R_gripper2base, t_gripper2base,   # Piper SDK 读的末端位姿
    R_target2cam,  t_target2cam,      # solvePnP 得
    method=cv2.CALIB_HAND_EYE_PARK)
```

#### 阶段 3：TCP / 法兰偏移标定

`RobotConfig.tcp_offset` 默认 `[0,0,0]`，但 Piper 夹爪装上后 TCP 在法兰前方一段距离。

- **四点法 / 六点法**：用夹爪尖端触碰固定尖点，采集 4~6 个不同姿态，解算 TCP 在法兰系的平移
- 输出填进 `config.py::RobotConfig.tcp_offset`
- **同时标定夹爪闭合时两指中心**（对应 `gripper0_right_eef` 语义）——这个坐标系必须和仿真侧对齐

#### 阶段 4：桌面 / 基座坐标系统一 ⚠️ 最易踩雷

代码硬性假设：**基座 z 轴竖直 + x/y 平行桌面**，于是只用一个 z offset 就能对齐。

**Piper 上要做**：

1. 用相机采集桌面点云，**RANSAC 拟合平面** → 得桌面法向和高度
2. 检查 Piper 基座坐标系是否与桌面对齐：
   - **对齐**（正装）→ 沿用 `measured_offset`，`model_z_offset = 基座z - 桌面z`
   - **不对齐**（倾斜/侧装）→ `measured_offset` 会抛 `ValueError`，必须**升级成完整刚体变换**：

```python
# 不再只取 z，保留完整变换
T_base2table = compute_rigid_transform(base_frame, table_frame)  # 6-DoF
```

3. 把 `table_offset` 改成 Piper 实测桌面高度

#### 阶段 5：夹爪标定

见 §4.3 表格（三项 P0）。

| 项 | 校准内容 | 方法 |
|---|---|---|
| `_MIN_GRASP_QPOS` | Piper 全闭时指关节读数 | 空夹到底读编码器（精度 ±0.5mm） |
| `gripper_width()` 的 `*2.0` | 单指读数 → 开合宽度映射 | 在 0/20/40/70mm 塞量块，拟合线性映射 |
| `align_down()` 四元数 | Piper 法兰系下"垂直向下" | 用 Piper URDF 的 FK 反推，**别沿用 Panda 常量** |

#### 阶段 6：端到端验证（论文没写，但必须做）

1. **点测精度**：模型 `get_position(obj)` vs 卷尺实测，残差目标 **< 5 mm**
2. **抓取闭环**：`grasp()` 能否稳定报 `grasped`（夹爪阈值对不对的直接检验）
3. **对齐测试**：`align_down()` 后夹爪是否真竖直向下（拍照目视）
4. **放置回归**：跑 `can_in_bin` 这类简单任务看成功率

### 8.3 三条实操提醒

1. **阶段 2 是唯一无法从论文抄的**。论文用一句 "calibrated" 带过，说明他们视为工程细节。**姿态多样性比数量更重要**（20 个位姿若姿态单一，`calibrateHandEye` 数值不稳）。
2. **阶段 4 是最可能踩雷的**。`measured_offset()` 里 `raise ValueError('A z-only table translation requires an upright base frame.')` 是硬性假设。Piper 若装在工作台边缘或倾斜基座上，这行会直接崩——**提前想好完整刚体变换的替代方案**。
3. **别跳过阶段 6**。论文自己在 Limitations 承认 "Imperfect contact dynamics in simulation may introduce failure modes"，并说 "real-world evaluation remains essential"。**他们自己也靠实机验证兜底。**

---

## 9. 真机任务设计（问题八 + 问题九）

### 9.1 仿真 vs 真机任务：**不一样，是"同技能、换物体"的类比任务**

| | 仿真 | 真机 |
|---|---|---|
| 任务数 | **15**（7 seen + 8 unseen） | **9**（分 seen / unseen 两档） |
| 试验数 | 30 次/任务 | **10 次/任务** |
| 本体 | Panda 单臂 | Franka Research 3 单臂 |
| 物体 | robosuite 仿真资产 | **真实物体，且刻意换掉** |

**具体对应关系**（真机清单来自项目页 rollout + 论文 Finding 4）：

| 仿真任务 | 真机任务 | 差异性质 |
|---|---|---|
| `tomato_near_potato`（番茄靠近土豆） | **move the hotdog away from the donut** | 物体**完全不同**，方向**相反** |
| `cube_stack_reverse`（绿方块叠红方块） | **stack the red cube on the green cube** | 物体同名但**叠放顺序对调** |
| `apple_juice_order` | **arrange objects from left to right by increasing size** | 去掉具体物体名，**抽象成 "objects"** |
| `bin_and_tray_simple` | **place utensils on tray and food into basket**（论文称 separate food and utensils） | 同构，物体真实化 |
| `set_table` | **set the table by putting bowl on plate and spoon next to it** | 同构，物体真实化 |
| `red_objects_in_basket` | **place all red objects into basket** | 同构 |
| `push_basket` | **push basket to the right** | 同构，方向具体化 |
| `close_drawer` | **close drawer** | 同构 |
| `shell_game` | **find the hidden cube under the cups and pick it up** | 同构 |
| `lemon_in_bin` | **lemon in bin**（论文列为真机 unseen） | 同构 |

> **规律**：Guava 故意让真机任务在**物体、场景、方向**上偏离仿真，只在**操作技能**上保持一致。这是**刻意的泛化测试**，不是偷懒。

### 9.2 为什么换了物体还能迁移

harness 把几何全屏蔽了。模型看到的是：

```
共享历史 + 一张 RGB 图 + 夹爪 6DoF 位姿 + 夹爪开度
```

它**不知道**物体是番茄还是热狗——只看到"有个可抓的物体"，然后调 `grasp(object)`。物体识别、位姿估计、点云配准全在工具内部（SAM3 + 深度）完成，**不经过模型**。

> **迁移的载体是"技能原语"，不是"物体"。**

### 9.3 真机**没有**任务文件，只有 instruction

| | 仿真 | 真机 |
|---|---|---|
| 任务文件（场景/物体/判据） | ✅ 有 | ❌ **完全没有** |
| 配置文件 yaml | ✅ 15 份 | ❌ 没有 |
| instruction 文本 | ✅ 在 yaml 里 | ⚠️ 只有论文/项目页里的自然语言 |

**仿真任务其实是两层文件**：

| 文件 | 内容 | 性质 |
|---|---|---|
| `guava/sim/tasks/<task>.py` | 场景搭建、物体、摆放随机化、**成功判据 `score_state()`**、reward | **物理侧** |
| `configs/<task>.yaml` | `task_name`（= instruction）、相机、randomize、turn budget | **配置侧** |

注意：**instruction 本身就在 yaml 里**，不是独立文件：

```yaml
# configs/can_in_bin.yaml
task_name: "Place the can inside the box."     # ← 这就是给模型的指令
sim:
  task: can_in_bin
  camera_views: [frontview]
```

**真机侧仓库里一个代码文件都没有**，四条证据：

1. README 明说：
   > "Physical-robot operation code is **not included** in this repository; deployment requires an implementation adapted to your own robot setup."
2. 全仓库按 `real|deploy|hardware|physical|franka|piper` 搜文件名 → 只命中 **2 个 png**（`guava_realworld_arxiv.png`、`real_world_comparison.png`），**0 个代码文件**
3. `guava/inference/study_protocols.py` 的任务目录只有 15 个**仿真**任务
4. `configs/` 18 份 yaml = 15 仿真任务 + 3 个 RL 变体，**没有真机配置**

> ⚠️ **易误判**：仓库里有 `guava/inference/remote_eval_client.py`，名字带 "remote"——但它是**远程模型**适配器（调 GPT-5.4 API），**不是远程机器人**。
> "Hosted model adapter for the benchmark's chat-style interface."

**所以真机侧你手上只有 instruction 文本**（来自论文 Figure 5 / 项目页 rollout）：

```
place all red objects into basket
set the table by putting bowl on plate and spoon next to it
place utensils on tray and food into basket
move the hotdog away from the donut
push basket to the right
arrange objects from left to right by increasing size
close drawer
stack the red cube on the green cube
find the hidden cube under the cups and pick it up
```

### 9.4 如何设置真机任务

#### 硬性约束（越界就会失败）

| 约束 | 原因 |
|---|---|
| **只用仿真里出现过的技能原语** | Guava 只有 `grasp / align / move / rotate / release / push`。引入拧螺丝、倒水、用工具 → 模型没学过 |
| **每步单张 RGB + 夹爪状态就够决策** | 不要设计需要多帧历史、力反馈隐变量的任务 |
| **任务可判成功** | 仿真靠几何 predicate（`score_state`）；真机要能用视觉/人工判定，且**子步骤也能记分** |
| **物体尺寸适配夹爪** | Piper 行程 0–70mm，物体宽度要留余量 |

#### 设计三步法（照抄 Guava）

```
第1步  从仿真任务里挑"技能骨架"（例：pick & place）
第2步  换物体 + 换场景，但技能骨架不动
       仿真：番茄靠近土豆 → 真机：热狗远离甜甜圈
       仿真：绿方块叠红方块 → 真机：红方块叠绿方块
第3步  按 seen / unseen 分两档，各 10 次试验
       seen   = 同技能 + 只换场景配置
       unseen = 新物体 / 新指令 / 新组合
```

#### 推荐的 Piper 起步任务集

你是**双臂**，但 Guava 是单臂——建议**先用单臂跑通**。可直接复用 RoboDojo 已内置的 6 个 Piper 任务，省去自己设计：

| 优先级 | 任务 | 技能骨架 |
|---|---|---|
| P0 | `put_objects_into_basket` | grasp + move + release（最简，先验证链路） |
| P0 | `stack_bowls` | 高精度 place（验证对齐） |
| P1 | `fill_pen_holder` | 多物体序列（验证长程） |
| P1 | `insert_charger` | 高精度 insert（验证接触） |
| P2 | `stand_up_bottles` / `stack_and_cover_blocks` | 非抓取操作（push / 精细调整） |

还可直接复用 RoboDojo-RealEval 的标准化硬件规格（省去场景设计）：

- 固定高度白色桌 **1.2 m × 1.2 m**
- 外框 **1.5 m × 1.5 m × 2.1 m**
- 黑色幕布控光 + 三条固定安装线性 LED
- 相机：**2× Gemini 305（腕）+ 1× Gemini 335L（头）**
- 每任务 10 trials，布局预采集后重放

#### 建议的任务文件组织

官方没给，**自己按"仿真侧的对称结构"建**：

```
your_project/
├── sim/tasks/<task>.py          # 仿真：场景 + score_state
└── real/tasks/<task>.yaml       # 真机：instruction + 物体 + 判据 + trial
```

真机 yaml 建议字段（对齐 Guava 的 config 结构）：

```yaml
task_id: put_objects_into_basket
task_name: "put the objects into the basket"   # ← 与仿真共用同一字符串
robot:
  type: piper
  arm: right            # 单臂起步（对齐 Guava 单臂设定）
  gripper: piper_hand
objects:
  - name: block_red
    approx_size: [0.04, 0.04, 0.04]
scene:
  table_height: 0.0     # 已标定
  camera: head
eval:
  trials: 10            # 对齐 Guava 真机协议
  success: <视觉判据 / 人工判分>
  sub_step_scoring: true
```

> **最关键的一条设计原则**：让 `task_name` 在仿真和真机两侧**共用同一个字符串**。
> 这是 Guava 能零样本迁移的抓手——模型看到的指令分布一致；也是你唯一能持续对齐两侧的锚点。
> **物体可以换、场景可以换，但指令和技能原语必须一致。**

---

## 10. 落地路线图（给执行者）

```
第0步  【1~2 天】用 robots=["UR5e"] 跑通
        目的：一次性暴露 6 处硬编码，不必先写 Piper 模型
        ├─ 改 env.py 的 body 名（fixed_mount0_base / gripper0_right_eef）
        ├─ 改 build_action 维度 8 → 7（6 轴 + 1 夹爪）
        ├─ 改 config.py 关节限位/home（7 → 6 个数）
        ├─ 换控制器 JSON
        └─ 改 ik_pose.py 的 URDF 路径与 [:7] → [:6]
              ↓
第1步  【2~3 天】写 Piper RobotModel 类（照 Panda 模板）
        ├─ 准备 piper_description（AgileX 官方 URDF）
        ├─ 实现 9 个必需属性（见 §7.6）
        ├─ 写 Piper 夹爪模型（用官方关节行程定义）
        └─ 用 check_custom_robot_model.py 验证
              ↓
第2步  【1 周】真机标定（见 §8，6 阶段）
        ├─ 相机内参
        ├─ 手眼标定 ★最耗时，姿态要多样
        ├─ TCP / 夹爪偏移
        ├─ 桌面/基座对齐 ⚠️ 可能需要 6-DoF 改造
        ├─ 夹爪三参数标定（P0）
        └─ 端到端验证（点测残差 < 5mm）
              ↓
第3步  【3~5 天】自建真机任务体系
        ├─ 写 real/tasks/<task>.yaml（instruction 与仿真共用）
        ├─ 选 2~3 个 P0 任务起步
        └─ 每任务 10 trials
              ↓
第4步  【持续】采集 → SFT → 验证
        ├─ 复用 collection / training 脚本
        ├─ 复用工具 schema 与 harness prompt
        └─ 对照 RoboDojo 真机榜（Piper 21.7%）作为基准线
```

### 可以复用的部分（不用重写）

- `task_name` 指令文本
- 工具 schema（`grasp/align/move/rotate/release`）
- harness 提示词（`guava/collection/system_prompt.txt`、`configs/prompts/sft_v13b_short.txt`）
- 采集循环（`guava/collection/`）
- SFT / GRPO 训练脚本（`scripts/run_sft_full.sh`、`run_grpo_full.sh`）
- 感知 SAM3 服务（引擎无关）
- 坐标变换层（`guava/tools/coordinate_frame.py`，只要接口一致）

### 必须重写的部分

- `guava/sim/` 全部 15 个 task（若走 RoboDojo/Isaac 路线）
- `guava/robot/ik/ik_pose.py`（换 URDF + 6 DOF）
- `guava/sim/env.py` 的 body 名与动作维度
- `guava/config.py` 的关节规格与夹爪阈值
- 全部真机侧代码（**从零开始**）

---

## 11. 风险清单 / 踩坑提示

| 风险 | 说明 | 应对 |
|---|---|---|
| **夹爪阈值误判** | `_MIN_GRASP_QPOS` 是 Panda 专用标定 | 按 Piper 重标，用 0/20/40/70mm 量块验证 |
| **观测错误** | `gripper_width() * 2.0` 映射不对 → 模型观测崩 | 重标映射，先单独验证 `gripper_width()` |
| **抓取朝向全错** | `align_down()` 四元数是 Panda 坐标系 | 用 Piper URDF 的 FK 反推 |
| **`measured_offset()` 抛异常** | 硬性假设基座 z 竖直、x/y 平行桌面 | 提前准备 6-DoF 刚体变换替代方案 |
| **命名残留 bug** | `can_in_bin.py` 里 `self.apple` 实际指向 can 物体，`_shaped_reward` 引用 `apple_body_id` | 改 task 时注意；先跑 `--dry-run` |
| **相机数量假设** | Guava 全流程假设"一张图" | 双臂/多相机需改观测层 |
| **真机失败模式** | RoboDojo 列出：camera noise / calibration error / arm latency / **gripper slip** / unstable contact / pose offsets；Guava 额外遇到 **controller abort** | 这些都不在仿真训练数据里，必须实机兜底 |
| **分数天花板低** | RoboDojo 真机最高仅 12.8%，Piper 21.7% | 别用"成功率不高"否定方案 |
| **本体差异阈值** | Piper X 上 9/10 模型得 0 分 | 本体差异过大则迁移归零，需谨慎评估改造深度 |
| **AI 检测/文档规范** | 若提交申请材料 | 见个人要求：篇幅、语气克制、不做绝对化断言 |

---

## 12. 附录

### 12.1 关键源码位置索引

| 功能 | 文件 |
|---|---|
| 环境包装（reset/step/capture） | `guava/sim/env.py` |
| 任务注册表 | `guava/sim/tasks/__init__.py`（`TASKS` 字典） |
| 任务示例（含 score_state） | `guava/sim/tasks/can_in_bin.py` |
| 任务分类（训练/评测） | `guava/task_catalog.py` |
| 配置 schema | `guava/config.py` |
| 真机配置示例 | `configs/can_in_bin.yaml` |
| 夹爪控制（3 处 P0 改动点） | `guava/robot/arm.py` |
| IK 求解器（URDF 硬编码） | `guava/robot/ik/ik_pose.py` |
| 坐标变换 / 标定偏移 | `guava/tools/coordinate_frame.py` |
| 相机渲染 | `guava/sim/camera.py` |
| 控制器配置 | `guava/sim/controllers/panda_joint_ctrl.json` |
| 评测协议与任务目录 | `guava/inference/study_protocols.py` |
| 采集循环 | `guava/collection/` |
| 数据系统提示词 | `guava/collection/system_prompt.txt` |
| SFT 短提示词 | `configs/prompts/sft_v13b_short.txt` |
| robosuite 机器人注册表 | `robosuite/models/robots/robot_model.py`（`REGISTERED_ROBOTS`） |
| robosuite 机器人模板 | `robosuite/models/robots/manipulators/panda_robot.py` |
| robosuite 自定义机器人校验 | `robosuite/scripts/check_custom_robot_model.py` |

### 12.2 参考来源

- Guava 论文：https://arxiv.org/abs/2606.18363 ｜ 全文 HTML：https://arxiv.org/html/2606.18363v2
- Guava 项目页：https://guava-harness.github.io/
- Guava 仓库：https://github.com/hdacnw/guava-release
- Guava-4B 模型：https://huggingface.co/AIcell/guava-v13b-qwen3.5-4b
- robosuite fork：https://github.com/hdacnw/robosuite
- RoboDojo 论文：https://arxiv.org/html/2607.04434v1
- RoboDojo 网站/榜单：https://robodojo-benchmark.com/
- RoboDojo 仿真/真机任务文档：https://robodojo-benchmark.com/doc
- AgileX PiPER 夹爪规格（0–70mm / 40N / 50N / CAN）：https://www.easymanua.ls/agilex/piper/manual?p=12
- GraspGen：https://github.com/NVlabs/GraspGen
- SAM3：https://github.com/facebookresearch/sam3

### 12.3 数据规模速查

| 项 | Guava | RoboDojo |
|---|---|---|
| 仿真任务 | 15（7 seen + 8 unseen） | 42 |
| 真机任务 | 9（10 trials each） | 18（三平台各 6） |
| 训练轨迹 | 2,268（含 714 扰动分支） | 3,500（+100 DLC） |
| 臂 / 相机 | 单臂 / 1 | 双臂 / 3 |
| 仿真引擎 | MuJoCo + robosuite | Isaac Sim + Isaac Lab |
| 仿真本体 | Franka Panda | ARX X5 |
| 真机本体 | Franka Research 3 | ARX X5 / Piper / Piper X |
| 真机最高成功率 | 90.0%（Guava-4B） | 12.8%（π0.5） |

---

**文档结束**
