# Guava → Piper 全流程实现方案

> **目标**：基于 `hdacnw/guava-release` 仓库，把仿真与真机的机械臂从 Franka Panda / FR3 替换为 **AgileX Piper（单臂）**，复用原 15 个任务（做必要的尺度与参数调整），跑通完整链路：
> **自采数据（教师 = GPT-6 Astra）→ SFT 微调 Qwen3.8-27B → 仿真验证成功率 → 真机部署**
>
> **编制日期**：2026-10-11
> **来源**：本方案整合两份输入 —— ① 《Guava 项目复现与改造：完整交接文档》（资料库，以下简称**交接文档**）；② 《Guava 项目技术调研交接文档》（独立调研，以下简称**调研文档**）。两者冲突处以源码/论文原文为准，本方案做最终裁决。
>
> **阅读约定**：标注 `[已验证]` = 直接来自源码或论文原文；`[推断]` = 合理判断，需执行者验证；`[TBD]` = 待确认项，见 §16.4。

---

## 0. 方案速览

### 0.1 一句话路线

**保留 MuJoCo + robosuite 内核，只把机器人换成 Piper，把原有 15 个任务按小工作空间做尺度调整后复用，然后用 GPT-6 Astra 重新采数据，SFT 微调 Qwen3.8-27B，仿真验证后部署真机。**

### 0.2 与原论文的差异对照

| 维度 | 原论文 Guava | 本方案 | 影响 |
|---|---|---|---|
| 仿真器 | MuJoCo 3.6.0 + robosuite fork | **不变** | 扰动分支/状态回滚/scoring 全部零成本保留 |
| 机械臂（仿真） | Franka Panda（7-DoF + 三指/平行夹爪） | **Piper 单臂（6-DoF + 平行夹爪）** | 需改 7 处硬编码 + 重调 IK/OSC |
| 机械臂（真机） | Franka Research 3 | **Piper 单臂** | 需自建真机 backend + 全套标定 |
| 教师模型 | GPT-5.4（OpenRouter） | **GPT-6 Astra** | 换 model ID 即可，接口不变 |
| 学生模型 | Qwen3.5-4B | **Qwen3.8-27B** | ⚠️ **显存与训练策略须重估**，见 §9 |
| 任务 | 15 个（自建，Panda 工作空间） | **复用 15 个 + 尺度调整** | 见 §6 |
| 夹爪 | 仿真=真机（同为 Franka Hand） | **仿真 Piper 夹爪 = 真机 Piper 夹爪**（需自建模型） | 对齐后仍可做 zero-shot |
| 相机 | 1 个（512×512，frontview/sideview） | **1 个**（对齐原设定） | 单臂单相机，不改观测层 |

### 0.3 关键决策一览

| 决策点 | 结论 | 依据 |
|---|---|---|
| 仿真器是否换 Isaac Lab | **不换** | Isaac Lab 有 3 处硬阻塞（状态回滚不兼容），工作量比换 Piper 高一个数量级 |
| 任务策略 | **复用原 15 个 + 缩放调整**（用户指定） | 交接文档另主张自定义任务，作为可选延伸（§6.6） |
| 单臂还是双臂 | **单臂** | harness 本就是单臂设计 `[已验证]` |
| 缩放策略 | **物体不变、桌子变小** | 风险最小，clearance 与抓取规划器基本免改 |
| SFT 方式 | **优先 LoRA / 视显存决定是否全参** | 27B 全参 SFT 显存需求远高于 4B，见 §9.1 |

---

## 1. 目标与范围

### 1.1 我们要做的事

1. 把 Guava 的仿真机器人从 Panda 换成 Piper，并保证 `home_pose / move / align / grasp / release` 五个基础工具能稳定执行
2. 把 15 个原任务按 Piper 工作空间做尺度与参数调整，全部能跑出成功轨迹
3. 用 **GPT-6 Astra** 作教师，重新采集基础轨迹 + 扰动恢复分支
4. 用采集数据 SFT 微调 **Qwen3.8-27B**
5. 在仿真里按论文口径验证成功率（三条基线对照）
6. 完成真机标定与部署，实现 zero-shot 迁移
7. （额外贡献）量化同尺度下 sim→real 的尺寸差异

### 1.2 明确不做的事

- **不换仿真器**（不迁移到 Isaac Lab / ManiSkill / 裸 MuJoCo）
- **不重写 harness 抽象层**——工具层（`grasp/align/move/rotate/close_gripper/release/home_pose`）只依赖末端位姿 + 夹爪开合 + 深度/点云，与仿真器无关，直接复用 `[已验证]`
- **不改扰动机制**——`branch.py` 的 7 种扰动与 checkpoint 回滚留在 MuJoCo，完全不用动
- **不改 scoring 谓词**——`scoring.py` 只读 `sim.data.body_xpos` / contacts / table offset，是纯物理量，与机械臂无关 `[已验证]`

### 1.3 交付物

| 交付物 | 说明 |
|---|---|
| Piper 仿真模型 | RobotModel 类 + 夹爪模型 + 控制器配置 |
| 调整后的 15 个任务 | 每个都能产出成功轨迹 |
| 训练数据集 | `finetune_data_native.jsonl`（含扰动分支） |
| SFT checkpoint | Qwen3.8-27B 微调权重 |
| 仿真评测报告 | 三条基线的成功率对照表 |
| 真机部署实现 | 工具 backend + 标定文件 + 任务复现方案 |
| 尺寸差异量化报告 | 额外贡献 |

---

## 2. 技术路线决策

### 2.1 为什么保留 MuJoCo + robosuite（方案 B）

| 工作项 | 难度 | 说明 |
|---|---|---|
| MuJoCo XML 换 Piper 模型 | 低 | AgileX 有开源模型，需验证质量 |
| IK / 控制维度适配 | 中 | 7-DoF → 6-DoF，OSC 重调 |
| 夹爪宽度语义映射 | 低 | 原代码 0–100 整数 → Piper 毫米行程 |
| `align` clearance 重标定 | 中 | 0.05/0.08/0.15 m 按 Panda 尺寸调的 |
| 抓取规划器重调 | 中 | PCA top-down 逻辑可复用，抓取姿态随夹爪几何变 |
| **scoring 谓词** | **零成本** | 纯物理量，与机械臂无关 |
| **状态快照 / 扰动分支** | **零成本** | 留在 MuJoCo 完全不用动 |
| **SFT / GRPO 全套** | **零成本** | 脚本与仿真器无关 |

> **论文最精妙的三个机制（扰动分支、状态回滚、scoring 谓词）全部零成本保留**，这是方案 B 的核心价值。

### 2.2 为什么不换 Isaac Lab

三处硬阻塞：

**① checkpoint 状态回滚架构不兼容（最大工作量）**
Guava 的扰动分支完全建立在 MuJoCo 全状态快照上。`guava/collection/checkpoint.py` pickle 的是 `xml` + `model_arrays` + `model_binary`（对应 `mj_getState`/`mj_setState`）。Isaac Lab（PhysX）**没有 XML 序列化回滚**，要自己存 articulation state + rigid body state + physics tensors，且 **contact solver 的 warm-starting 数据恢复不了** → 分支恢复的接触状态与父轨迹不一致。而"抓住物体后被扰动"恰对接触历史敏感，语义会漂移且难发现。**架构级重写，预期 3–5 周纯工程。**

**② 控制器要重写**——composite controller（OSC+IK）需重做，且 `gripper_width` 语义要重新定义。

**③ 视觉管线吞吐成瓶颈**——Isaac Sim 渲染是 RTX 光追，headless 也需 Vulkan/EGL，通常比 MuJoCo EGL 慢一个量级。2000+ 轨迹 × 每条约 20–30 turn × 每 turn 一图，成本要先算清。

**分层可行性评估**：

| 目标 | 可行性 | 说明 |
|---|---|---|
| 复现方法有效性（22%→80%+、扰动消融有效） | 高 ~85% | 核心逻辑对仿真器依赖轻 |
| 复现绝对数字（仿真 87%） | 中 ~50% | PhysX 接触行为与 MuJoCo 不同 |
| 复现真机零样本 90% | 低 ~25% | sim2real gap 是主要风险 |
| GRPO | 中高 ~70% | rollout 吞吐架构要改 |

### 2.3 任务策略：复用 + 缩放（按用户指定）

用户指定**复用原 15 个任务**。这与交接文档 §13 的"自定义任务"主张并存——本方案主线走复用，把自定义任务列为阶段 P8 的可选延伸（见 §6.6）。

**复用的代价**：原任务布局（`can_in_bin` 的 x_range ±0.17、`set_table` 三件套、抽屉柜）是在 Panda 工作空间下调的。直接搬到 Piper，**桌面可用区域会小到很多原任务物理放不下**。因此必须做尺度调整（§6）。

### 2.4 单臂 Piper

可行。harness 本就是单臂设计 `[已验证]`：

```python
# 只是预留多臂接口，不构成要求
dist = min(np.linalg.norm(...) for arm in self.robots[0].arms)
```

VR 双臂 Piper 遥操作经验是加分项，但不是复现前提。

---

## 3. 总体架构与数据流

### 3.1 分层边界（必须理解，决定改动范围）

```
┌─────────────────────────────────────────────────────┐
│  模型侧（不用改）                                      │
│  GPT-6 Astra（教师）/ Qwen3.8-27B（学生）              │
│  输入：RGB 图 + 夹爪 6DoF + 夹爪开度 + 工具返回文本      │
│  输出：<think>...</think> + 一次语义工具调用            │
└──────────────────┬──────────────────────────────────┘
                   │ 工具调用（物体引用式）
┌──────────────────▼──────────────────────────────────┐
│  工具层（不用改）  guava/tools/                        │
│  get_position / get_position_and_size / grasp /      │
│  align / move / rotate / close_gripper /             │
│  release / home_pose                                 │
│  ⚠️ 只依赖末端位姿 + 夹爪 + 深度，与仿真器无关            │
└──────────────────┬──────────────────────────────────┘
                   │ RoboEnv 接口
┌──────────────────▼──────────────────────────────────┐
│  环境适配层（★要改）  guava/sim/env.py + robot/        │
│  reset / step / capture / eef_pose_base / score      │
│  ← 这里是 Piper 接入的主战场                            │
└──────────────────┬──────────────────────────────────┘
                   │
┌──────────────────▼──────────────────────────────────┐
│  仿真内核（不用改）  MuJoCo + robosuite fork            │
│  scoring.py 谓词 / checkpoint 回滚 / branch 扰动       │
└─────────────────────────────────────────────────────┘
```

> **核心判断**：改动集中在"环境适配层"，模型层与工具层几乎为零。这是本方案工作量可控的根本原因。

### 3.2 完整数据流

```
[P0 环境] → [P1 Piper 接入] → [P2 任务调整]
                                    ↓
[P3 采集]  GPT-6 Astra 在随机化场景跑 harness
           ├─ 基础轨迹（成功即存）
           └─ 从 checkpoint 注入扰动 → 恢复成功轨迹
                                    ↓
[P4 清洗]  18 项确定性过滤 → 人工目视复核 → 转 native 格式
                                    ↓
[P5 训练]  SFT Qwen3.8-27B（可选 GRPO）
                                    ↓
[P6 验证]  仿真三条基线对照（裸模型 / SFT / GPT-6 Astra）
                                    ↓
[P7 部署]  真机标定 → 工具 backend → 真机任务复现 → zero-shot 验证
                                    ↓
[P8 贡献]  尺寸差异量化 + scale-generalization 消融
```

---

## 4. 阶段 P0：环境搭建

### 4.1 前置条件

- Linux x86-64、Python **3.11**、CUDA GPU
- `git`、`uv`（验证版本 0.11.24）
- **SAM3 权重访问权限**（[HuggingFace facebook/sam3](https://huggingface.co/facebook/sam3)）—— ⚠️ **阻塞项，最先申请**
- 端口 8000（vLLM）与 8114（SAM3）空闲

### 4.2 克隆与初始化

```bash
git clone --branch main https://github.com/hdacnw/guava-release.git
cd guava-release
git submodule update --init third_party/robosuite third_party/sam3
python3 scripts/setup_sam3_compat.py
python3 scripts/setup_sam3_compat.py --check
export MUJOCO_GL=egl
```

> ⚠️ **第一个坑**：Guava 用的**不是上游 robosuite**，而是作者 fork（`.gitmodules` → `hdacnw/robosuite`，editable 安装）。**pip 装官方 robosuite 大概率跑不通**（fork 有新增物体与控制器改动）。必须走 submodule。

### 4.3 四套隔离环境（⚠️ 关键坑）

```bash
# 评测环境
UV_PROJECT_ENVIRONMENT=.venv-eval  uv sync --locked --no-default-groups --group eval
# SAM3 感知
UV_PROJECT_ENVIRONMENT=.venv-sam3  uv sync --locked --no-default-groups --group sam3
# 本地推理
UV_PROJECT_ENVIRONMENT=.venv-serve uv sync --locked --no-default-groups --group serve
# 训练（另建 venv，Torch 栈不同）
uv venv .venv-train --python 3.11
uv pip install --python .venv-train torch==2.11.0
uv pip install --python .venv-train --no-build-isolation -r requirements-train.txt
```

**依赖组内容** `[已验证]`：

| 组 | 关键依赖 |
|---|---|
| `eval` | `mujoco==3.6.0`、robosuite(fork)、viser、`opencv-python==4.11.0.86`、`gymnasium>=1.2.3`、`pybullet>=3.2.7` |
| `sam3` | `sam3`、`torch==2.9.1`、`torchvision==0.24.1` |
| `serve` | `vllm==0.29.0`、`torch==2.13.0+cu130`、`cuda-toolkit[nvcc,cccl]==13.0.3.0` |

> ⚠️ README 明确警告：**四套环境绝不能混装**（SAM3 与 vLLM 需不同 Torch 版本）。**不要用 `--all-groups`**。本地 vLLM 需宿主 C++ 编译器（`build-essential`）。

### 4.4 启动服务

```bash
export MUJOCO_GL=egl                                  # 无显示器服务器必须设
.venv-sam3/bin/python -m guava.scripts.sam3_server --port 8114 --device cuda &
export OPENROUTER_API_KEY=...                         # 或对应教师的 API key
```

> 感知是 harness 入口：`get_position` / `get_position_and_size` 的位置估计全来自 SAM3 点云分割。**SAM3 跑不起来整条 pipeline 归零。**

### 4.5 基线验证（必须先做，确认原项目能跑）

```bash
# ① dry-run（零成本，不起服务不调 API）
.venv-eval/bin/python -m guava.inference.run_study \
  --models openai/gpt-5.4 --tasks can_in_bin --episodes 1 \
  --output runs/gpt-can-in-bin --dry-run

# ② 官方权重 benchmark —— 确认 harness 本身无问题
.venv-eval/bin/python -m guava.inference.run_study \
  --provider local --models AIcell/guava-v13b-qwen3.5-4b \
  --episodes 30 --seed 42 --output runs/benchmark

# ③ Qwen3.5-4B 裸模型基线
.venv-eval/bin/python -m guava.inference.run_study \
  --provider local --models Qwen/Qwen3.5-4B \
  --episodes 30 --seed 42 --output runs/qwen-base
```

**P0 验收**：Panda 上原 15 任务能跑出轨迹，官方权重 benchmark 复现出与论文同量级数字。

> ⚠️ 官方权重 `AIcell/guava-v13b-qwen3.5-4b` 有三个已知问题 `[已验证, HF 模型卡]`：
> - 未评测（"No evaluation results. No success rates, no held-out scores."）
> - 数据集无 held-out split，checkpoint 是 step 213，未按验证指标选择
> - 训练数据有未解决的物理间隙问题（`05-24__push_cereal__trial_0308`）
>
> 因此它只作**管线连通性验证**，不作性能基准。

---

## 5. 阶段 P1：Piper 接入仿真

### 5.1 为什么不能只改 `robots=["Panda"]`

robosuite 用**类名字符串**做字典查找，无回退机制：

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

已注册机器人：`Panda, Sawyer, Baxter, Jaco, Kinova3, IIWA, UR5e, SpotArm, Tiago, GR1 系列, XArm7` —— **没有 Piper**。

> **省力起手式**：先把 `robots=["Panda"]` 换成 `robots=["UR5e"]`（已注册的 6 轴臂）。这一步**不用先写 Piper 模型**，就能一次性暴露下面全部 7 处硬编码，风险最低。

### 5.2 Piper RobotModel 类

照 `robosuite/models/robots/manipulators/panda_robot.py` 写：

```python
import numpy as np
from robosuite.models.robots.manipulators.manipulator_model import ManipulatorModel
from robosuite.utils.mjcf_utils import xml_path_completion

class Piper(ManipulatorModel):
    """AgileX Piper — 6-DoF single arm."""

    arms = ["right"]

    def __init__(self, idn=0):
        super().__init__(xml_path_completion("robots/piper/robot.xml"), idn=idn)
        # 阻尼按 Piper 实际 URDF 设
        self.set_joint_attribute(attrib="damping",
                                 values=np.array((0.1,)*6))

    @property
    def default_base(self):              return "RethinkMount"   # 按实际底座改
    @property
    def default_gripper(self):           return {"right": "PiperGripper"}
    @property
    def default_controller_config(self): return {"right": "default_piper"}
    @property
    def init_qpos(self):                 return np.array([...])   # 6 个数
    @property
    def base_xpos_offset(self):
        return {"bins":  (...), "empty": (...),
                "table": lambda table_length: (...)}              # 按 Piper 调
    @property
    def top_offset(self):                return np.array((0, 0, 1.0))
    @property
    def _horizontal_radius(self):        return 0.5
    @property
    def arm_type(self):                  return "single"
```

**必需属性清单**（缺一不可）：
`arms` / `default_base` / `default_gripper` / `default_controller_config` / `init_qpos` / `base_xpos_offset` / `top_offset` / `_horizontal_radius` / `arm_type`

**验证**：robosuite 自带官方校验脚本：

```bash
python -m robosuite.scripts.check_custom_robot_model --robot Piper
python -m robosuite.scripts.check_custom_robot_model --robot-xml-file piper/robot.xml
```

它检查：XML 关节命名约定（`torso`/`head`/`leg`/`gripper`/`base` 前缀；无前缀 = arm 关节）、arm 关节顺序（右臂在前）、必须有 `robot0_{eef_name}` 挂载 body（缺了直接 `exit(1)`）。
⚠️ 它**明确不检查**"电机顺序是否与关节顺序一致"，需人工核对。

### 5.3 七处必须改动清单

**关键：其中 6 处不在任务文件里**，所以"任务文件其他不变"这个前提保证不了能跑。

| # | 位置 | 硬编码内容 | 改成 |
|---|---|---|---|
| 1 | `guava/sim/env.py:88-89` | `body_name2id("fixed_mount0_base")`、`("gripper0_right_eef")` | Piper 对应的 body 名（按机型动态取更稳） |
| 2 | `guava/sim/env.py:142-145` | `build_action` 输出 **8 维** `[joints(7), gripper]` | **7 维** `[joints(6), gripper]` |
| 3 | `guava/config.py:76-84` | `joint_lower/upper/rest/home_joints` 全 **7 个数** | 按 Piper 规格改 **6 个数** |
| 4 | `guava/sim/controllers/panda_joint_ctrl.json` | Panda 专用控制器 | Piper 版（6 关节 + GRIP） |
| 5 | `guava/robot/ik/ik_pose.py:50-55` | `franka_panda/panda.urdf`、`[:7]` | Piper URDF、`[:6]` |
| 6 | `guava/config.py:60` | `graspgen_franka_panda.yml` | Piper 版 GraspGen 配置 |
| 7 | `scripts/filter_trajectories.py` | `gripper_width_outside_0_100` 检查（夹爪宽度语义是 0–100 整数） | 同步改为 Piper 毫米行程语义 |

另外每个任务文件的 `_load_model` 都调 `robot_model.base_xpos_offset["table"]`，**Piper 类必须提供**，否则连场景都搭不起来。

### 5.4 夹爪改造（3 处 P0，最重要）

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

| 优先级 | 改动 | 说明 | 方法 |
|---|---|---|---|
| **P0** | `_MIN_GRASP_QPOS = 0.0015` | Panda 专用标定；Piper 编码器分辨率/传动比不同 → 会误判"夹住了"或反复报 `closed` | 空夹到底读编码器 |
| **P0** | `gripper_width()` 的 `gripper_qpos() * 2.0` | 硬编码"单指×2 = 开合"；Piper 映射不同 → **模型观测错误，策略直接崩** | 0/20/40/70mm 塞量块拟合 |
| **P0** | `align_down()` 的"垂直向下"四元数 | 按 Panda 夹爪坐标系写死；Piper 法兰系不同 → 抓取朝向全错 | 用 Piper URDF 的 FK 反推 |

```python
# 问题代码 1：单指×2 假设
def gripper_width(self) -> float:
    return float(self.env.gripper_qpos() * 2.0)

# 问题代码 2：Panda 坐标系写死的垂直朝下
def align_down(self) -> str:
    straight_down = np.array([0.0, np.cos(yaw/2), np.sin(yaw/2), 0.0])
```

**Piper 夹爪实际参数**（AgileX 官方手册）：

| 项 | 值 |
|---|---|
| 开合行程 | **0–70 mm**（单指约 35 mm） |
| 夹持力 | 额定 **40 N** / 最大 **50 N** |
| 精度 | ±0.5 mm |
| 通信 | **CAN**，集成控制器，自带力控 |
| 指面材质 | 橡胶 |

> **建议**：直接用 AgileX 官方 `piper_description`（含夹爪关节行程定义）替换 robosuite 的夹爪模型，比手调参数可靠。

> **好消息**：模型侧、SFT 数据格式、工具 schema **都不用改**——模型只调 `grasp()` / `release()` 语义工具，具体开合由 harness 内部 `_gripper_fraction` 循环渐进控制（每次 ±0.05）。改动**全部集中在 `arm.py` 的夹爪方法和 `config.py` 的阈值参数**。

### 5.5 物理约束（⚠️ 先算再动）

**Piper 臂展 vs FR3 臂展差异显著，必须先核实 AgileX 官方 datasheet。**

> **纠正**：交接文档提到"Piper 臂展约 355 mm"，**该数字未经核实，不要直接引用**。请查官方 datasheet 确认后再决定缩放比例。**这个数直接决定桌面能开多大。**

原任务布局在 Panda 工作空间下设计，直接搬到 Piper，桌面可用区域会小到很多原任务物理放不下。三条出路：

1. **缩小物体与桌面尺度** —— 推荐，代价最小
2. 换一套适配小工作空间的任务 —— 属自定义任务路线
3. 只做长时序组合类任务

### 5.6 P1 验收标准

- [ ] `check_custom_robot_model.py` 通过
- [ ] 三个基础工具稳定执行：`home_pose` / `move` / `align`
- [ ] 完成一次完整抓取（`grasp` 返回 `grasped`）
- [ ] `gripper_width()` 读数与量块实测吻合
- [ ] `align_down()` 后夹爪目视确认竖直向下

---

## 6. 阶段 P2：任务复用与缩放调整

### 6.1 缩放策略：物体不变、桌子变小

**不要匀速缩。** 保留物体绝对尺寸，缩小的是**工作空间和物体间距**。

**理由**：这样 `clearance` 和抓取规划器基本不用改，只改 YAML 的 x/y_range，**风险最小**。

真机侧则相反：桌面按缩小后的尺寸做实物，Piper 工作空间刚好覆盖，深度精度红利吃满。

### 6.2 必须同步缩放的参数（不改会直接崩）

harness 里所有空间参数是**绝对米数，不是比例** `[已验证]`：

| 参数 | 原值 | 位置 |
|---|---|---|
| `clearance` 三档 | 0.05 / 0.08 / 0.15 m | 论文附录 A.1 / tools |
| 抓取扰动位移 | 0.03–0.06 m | `guava/collection/branch.py` `_GRASP_DISPLACE_RANGE` |
| align 后物体位移 | 0.07–0.14 m | `branch.py` `_ALIGN_DISPLACE_RANGE` |
| 错误姿态偏移 | ±30–90° | `branch.py` `_ORIENTATION_OFFSET_RANGE` |
| 各任务 randomize 范围 | ±0.17 m 等 | 各任务 YAML |
| 相机内运动速度 | 0.5 / 1.0 / 5.0 | 各任务 YAML |

缩放系数 k 之后这些全部要乘 k，否则 `align` 手放太远、抓取落空。`motion_speed` 也要重标（小尺度下要么太慢要么冲击过大）。

> **物理侧隐患**：小物体质量下降后要检查 MuJoCo `timestep` 和 solver iterations（轻物体 + 细接触容易穿透/抖动）；平行夹爪夹小物体时接触面积小，对位置误差更敏感。

### 6.3 15 个原任务的三层结构（调整要动哪层）

| 层 | 文件 | 改什么 |
|---|---|---|
| ① YAML | `configs/<task>.yaml` | `task_name`、`randomize` 范围、`camera_views`、`motion_speed`、`object_aliases` |
| ② 环境类 | `guava/sim/tasks/<task>.py` | `_load_model` 的 `table_full_size`、物体 scale、放置范围 |
| ③ 权威判定 | `score_state()` + `scoring.py` | **不改**（纯物理量） |

**scoring 的 5 个谓词**（复用原任务时保持不动）：

| 谓词 | 判定逻辑 |
|---|---|
| `touch(a,b)` | 接触对出现在 MuJoCo contacts 里 |
| `released(n)` | `not o[n]['held']` |
| `supported(n)` | 接触桌面 且 xy 在桌面半长内 且 `p[2] > table[2] - 0.025` |
| `upright(n)` | `rotation[2,2] > cos(30°)`（倾角 < 30°） |
| `inside(n,c,half_xy,low_z,high_z)` | 转到容器局部坐标系后，xy 在半长内、z 在区间内 |

**关键设计：稀疏奖励永远压稠密奖励** `[已验证]`——必须保留：

```python
def shaped_reward(task, action=None):
    """Dense guidance cannot count as success when the authoritative scorer fails."""
    if task.score()['success']:
        return 1.0
    return min(float(task._shaped_reward(action)), float(np.nextafter(1.0, 0.0)))
```

保证 RL 阶段不会靠 shaped reward 伪造成功。

### 6.4 逐任务调整建议

| 任务 | 调整重点 | 预期影响 |
|---|---|---|
| `can_in_bin` | 缩 x/y_range；bin 尺寸可保留 | 影响最小（语义清晰、容错高） |
| `pick_up_carrot` | 缩范围；注意 `rotation: false`（`_CARROT_FLAT_QUAT` 覆盖采样四元数） | 影响最小 |
| `lemon_in_bin` | 缩范围 | 影响最小 |
| `push_basket` | 缩行程 | 影响小 |
| `push_pot` | 缩行程 | 影响小 |
| `close_drawer` | **抽屉柜需按 Piper 臂展重做尺寸** | 中等 |
| `tomato_near_potato` | 缩相对距离 | 中等 |
| `cube_stack_reverse` | 方块尺寸与相对尺寸关系 | 中等（依赖相对尺寸） |
| `apple_juice_order` / `_reverse` | 缩间距 | 中等（依赖相对尺寸） |
| `remove_cube_from_tray` | 缩托盘 | 中等 |
| `red_objects_in_basket` | 缩范围；`motion_speed: 5` | 中等 |
| `shell_game` | **必须保持 `camera_views: [sideview]`、`colors/lighting` 全 false**（否则"杯子下藏方块"的位置线索会泄漏）；`motion_speed: 5` | 较难 |
| `bin_and_tray_simple` | 缩布局（原 `motion_speed` 与前缀一致） | 长时序，掉分多 |
| `set_table` | 缩三件套布局；`motion_speed: 0.5`，`total_trials: 150`，`num_workers: 4` | 长时序，掉分最多 |

**任务间配置差异参考** `[已验证]`：

```yaml
# shell_game：必须固定视觉
camera_views: [sideview]
motion_speed: 5
randomize:
  colors: false
  lighting: false

# set_table
motion_speed: 0.5
total_trials: 150
num_workers: 4

# pick_up_carrot
randomize:
  rotation: false     # _CARROT_FLAT_QUAT overrides the sampled quat anyway

# red_objects_in_basket：YAML 里没有 grasp 字段（走默认）
```

### 6.5 三类影响预判

**① 会掉分的（改对了也会掉）**

| 类型 | 任务 | 原因 |
|---|---|---|
| 长时序组合掉最多 | `set_table` / `bin_and_tray_simple` / `shell_game` | 每个动作都有误差，按步数累积；桌面缩小 → 自由度减少 → 容错压缩。论文里这三个本就最难（63.3% / 80.0% 附近），缩放后大概率落到 40–60% |
| 相对精度任务次之 | `cube_stack_reverse` / `apple_juice_order` | 依赖物体相对尺寸关系，缩小后绝对误差占比变大 |
| 单纯抓放受影响最小 | `can_in_bin` / `pick_up_*` | 语义清晰、容错高 |

**② 反而变好的（真实收益）**

| 收益 | 说明 |
|---|---|
| sim-to-real 精度提升 | D435 深度噪声在 0.3–0.8 m 区间最差；工作空间缩小意味着物体落在 0.2–0.5 m 甜区 |
| 视觉感知更容易 | 512×512 下物体更近 → 像素占比更大 → SAM3 分割和点云质量提升；`shell_game` 这类遮挡判定会明显变稳 |

**③ 预期数字**

保守估计：**seen tasks 掉 5–10 点，长时序组合掉 15–25 点**。即 seen 仍保 75%+，overall 从 87% 掉到 **60–70%** 区间。

> ⚠️ **最重要的一点**：缩放后**不要直接拿绝对成功率对标论文**，必须在同尺度下跑一遍基线，否则数字不可比。
> **正确做法**：报告**同配置下的相对增益**（裸模型 → SFT 后）。那才是我们的贡献，也是审稿人最会盯的点。

### 6.6 可选延伸：自定义任务（交接文档主张的路线）

如果复用任务调不动，可退到自定义任务。**硬约束**：

- `score_state` **只能用 `scoring.py` 的 5 个谓词组合**，不能用 reward 阈值——否则 GRPO 被 shaped reward 污染
- 物体名必须有 `object_aliases` 映射，覆盖 LLM 所有可能说法
- **任务 ID 不能撞 `BENCHMARK_TASKS`**，否则采集数据被过滤器排除
- 成功判定要能被扰动恢复——失败若无法通过"重新观察 + 修正动作"恢复，该任务产不出训练信号

**小工作空间设计原则**：

- **用物体尺寸换空间**：保留 3–8 cm 量级日常小物，桌面开 30×40 cm 左右
- **优先"关系型"而非"精确型"**："把 A 放到 B 旁边"优于"按大小排序""叠塔"
- **动作数控制在 6–12 步**
- **物体数量 ≤ 5 个**（SAM3 + 点云在遮挡下退化）

**任务提案**（若走此路线）：

| 类别 | 任务 |
|---|---|
| seen 类 | `place_bowl_on_plate`（`supported` + `inside`）、`put_all_cups_on_tray`、`push_block_to_edge`、`open_lid_and_drop_in` |
| unseen 类 | 换新物体（同语义不同实例）、换指令（如 "put the cup under the plate"）、换组合（`set_table` 缩到 2–3 件） |
| 扰动友好类（重点） | "从一堆里挑出目标物并放入容器"——抓错可松开重来，比"精确叠塔"更适合产恢复轨迹 |

**⚠️ 隐性成本**：自定义任务最大的成本不是写代码，是**真机侧要能复现**。设计时同步想清楚真机怎么搭（几个物体、是否需标定、摆放怎么标定）。

**建议规模**：先定 **4–6 个任务**（两 seen、两 unseen、两扰动友好）。

---

## 7. 阶段 P3：数据采集

### 7.1 数据流全景

```
阶段 0: 服务与配置
  SAM3 感知服务 (:8114) + YAML 任务配置 + robosuite/MuJoCo (EGL) + GPT-6 Astra
    ↓
阶段 1: 基础轨迹采集 (collect_release.py)
  随机化场景 → 逐 turn 存 checkpoint → 教师跑 perception-action loop
  产出: trajectories/*.json + checkpoints/trial_NNNN_turnK.pkl
  只有 success_1 且 quality.eligible 的轨迹自动进 finetune_data
    ↓
阶段 2: 扰动分支采集 (collect_branches.py + branch.py)
  从成功轨迹 checkpoint 出发 → 注入失败 → 教师观察并恢复 → 只保留成功恢复
    ↓
阶段 3: 确定性过滤 (filter_trajectories.py)   ← P4
阶段 4: 格式转换 (convert_to_native.py)        ← P4
阶段 5: SFT → 可选 GRPO                        ← P5
```

### 7.2 教师模型配置（GPT-6 Astra）

**要改的地方**：

| 位置 | 改什么 |
|---|---|
| `guava/config.py::LLMConfig` | `model` 默认值改为 GPT-6 Astra 的 provider model ID |
| `configs/<task>.yaml` 的 `llm` 段 | 若有显式指定，同步改 |
| `guava/inference/study_protocols.py::MODELS` | 加入新模型条目（含 pinned revision 若有） |
| 采集/评测命令 | `--models <provider>/<model-id>` |

**示例**：

```bash
.venv-eval/bin/python -m guava.scripts.collect_release \
  --task can_in_bin --trials 1 --seed 42 --max-turns 25 \
  --model <GPT-6-Astra 的 provider model ID> \
  --output data/collect/can_in_bin
```

> `[TBD]` GPT-6 Astra 的**确切 provider model ID 待填**（OpenRouter / 直连 API 命名不同）。若走 OpenRouter，设 `OPENROUTER_API_KEY`；若直连，用 `--provider openai` 或对应 provider，设对应 key。
>
> ⚠️ **注意**：如果 GPT-6 Astra 是 reasoning 模型，`remote_eval_client.py` 里已处理"reasoning 模型可能拒绝 temperature"的情况（"Leave sampling to the hosted provider"），但需实测确认返回格式（`finish_reason == 'stop'` 且无 tool_calls 才接受）。

### 7.3 阶段 1：基础轨迹采集

```bash
.venv-eval/bin/python -m guava.scripts.collect_release \
  --task can_in_bin --trials 1 --seed 42 --max-turns 25 \
  --output data/collect/can_in_bin
```

**每 turn 存两类东西** `[已验证]`：

| 产物 | 内容 | 用途 |
|---|---|---|
| `trajectories/trial_NNNN_turnK.json` | ShareGPT 对话：system / human(图像+指令) / gpt(think+tool_call) / tool(结果文本+图像) | 直接可读的训练样本 |
| `checkpoints/trial_NNNN_turnK.pkl` | MuJoCo `xml` + `model_arrays` + `model_binary` + 相机/控制器状态 + `messages` + `tool_name`/`tool_args`/`grasped_object`/`gripper_fraction` | **分支采样的状态回滚点** |

> ⚠️ checkpoint 的 `version` **必须是 2 且含 `snapshot`**。`branch.py` 的 `validate_parent` 硬性拒绝 legacy：
> > "Legacy checkpoint lacks camera, controller and exact history state. Use a verified version-2 parent; legacy warm replay is not collection-safe."

**写入策略**：`trajectory.py::save_trajectory` 只把 `success and quality.eligible` 的记录 append 进合并的 `finetune_data.jsonl`，文件名带 `success_1` / `success_0` 标签。

**随机化维度**：物体位姿、相机视角、光照、初始位置（改 `--seed` 换整套初始化）。同时保存深度图供抓取规划器用。

### 7.4 阶段 2：扰动分支采集

```bash
.venv-eval/bin/python -m guava.scripts.collect_branches \
  --config configs/can_in_bin.yaml \
  --baseline_dir data/collect/can_in_bin \
  --output_dir data/branches/can_in_bin \
  --max-branches 3 \
  --perturbations grasp_failure object_moved_align drop_during_transport
```

**7 种扰动的触发条件与实现** `[已验证]`：

| 扰动 | 触发动作 | 前置条件 | 实现 | 注入时机 |
|---|---|---|---|---|
| `grasp_failure` | `grasp` | 无 | 夹爪位姿随机位移 0.03–0.06 m | `pre_close` |
| `drop_during_transport` | `move` `align` `rotate` `home_pose` | `gripper_fraction < 0.9` 且握着物体 | 被抓物位移 0.03–0.06 m | `pre` |
| `object_moved_align` | `align` | 无 | 目标物位移 0.07–0.14 m | `post` |
| `wrong_object` | `grasp` `align` `get_position` `get_position_and_size` | 物体词表 > 1 | target 参数换成另一物体 | `pre` |
| `wrong_approach_side` | `align` | 当前 position ∈ left/right/front/back | 换另一 approach side | `pre` |
| `wrong_orientation` | `rotate` | 无 | `angle_deg` 加 ±30–90° | `pre` |
| `fresh_start` | 所有状态改变类动作 | `turn_idx > 1` | 无扰动，从中间状态清空历史重启 | `post` |

> **`fresh_start` 的价值**：让模型见到"任务执行到一半"的状态却不依赖之前的推理。论文 §2.2 明确说这是为了暴露模型于不同执行阶段。

### 7.5 规模与耗时 ⚠️ 必读坑

**`--max-branches` 默认是 1**，README 写明是 "Explicit cap for bounded pilots"。**要做足 2,268 条规模必须显式调大**，否则扰动分支样本严重不足——而扰动分支正是全文最强消融。

**目标规模换算** `[推断]`：
- 论文 2,268 条 ≈ **38% 为扰动分支**
- `--max-turns 25` 时，单成功 episode 约 20+ turns
- 按每 turn 一条监督样本估算：需约 **100–150 个成功基础 episode** 再乘分支系数

**扰动分支的消融价值**（论文最强结论，我们的核心卖点）：

| 训练集 | Unseen 成功率 | Overall |
|---|---|---|
| 含扰动分支 | **90.8%** | **87.1%** |
| 不含扰动 | 77.1% | 79.3% |

**三件脚本不管、必须人做的事**：
1. 申请 SAM3 权重权限
2. **目视复核过滤后的轨迹**
3. 拼装 `finetune_data.jsonl`（脚本只出 manifest，不组装数据集）

### 7.6 P3 验收标准

- [ ] 每个任务至少产出 1 条成功基础轨迹
- [ ] 每个任务至少产出 1 条成功恢复分支
- [ ] checkpoint 全部为 version-2 且含 snapshot
- [ ] 总规模达到目标的 ≥ 80%（含扰动占比 ≥ 30%）

---

## 8. 阶段 P4：数据清洗与格式转换

### 8.1 阶段 3：确定性过滤

```bash
.venv-eval/bin/python scripts/filter_trajectories.py \
  data/collect/can_in_bin data/branches/can_in_bin \
  --output data/can-in-bin-filter.json
```

> docstring 明确："Never edits reasoning, actions or labels. Writes an acceptance manifest, **not** a reconstructed training dataset."

**硬性 error（直接 reject）** `[已验证]`：

| 检查项 | 含义 |
|---|---|
| `invalid_tool_json` | 工具调用 JSON 无法解析 |
| `nonfinite_argument` | 参数含 NaN/Inf |
| `gripper_width_outside_0_100` | 夹爪宽度越界（⚠️ **Piper 改造后此检查要同步改**） |
| `conflicting_target_arguments` | 同时出现 `target_name`/`target`/`object_name` 中两个以上 |
| `action_count_outside_limit` | 动作数 > 30（默认）或为 0 |
| `empty_supervised_reasoning` | `<think>` 为空或缺失（且该 turn 未标 `loss: False`） |
| `missing_explicit_completion` | 末轮不是 `from: gpt`、不以 `Task complete.` 结尾、或残留 tool_call 标签 |
| `invalid_images` / `missing_image` | images 字段非 list、占位符数量不匹配、图片文件缺失 |
| `image_placeholder_mismatch` | 占位符数 ≠ images 列表长度 |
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

### 8.2 人工目视复核（必需）

论文 §2.2 的四步流程：**仿真器成功谓词给初始标签 → 自动一致性检查 → 人工目视复核 → 有证据的修正、无解的剔除**。

脚本只承担第 2 步和部分第 3 步。**第 3 步必须人做。**

### 8.3 阶段 4：转 native 格式

先把验收记录手工拼成 `data/MY_DATASET/finetune_data.jsonl`，然后：

```bash
.venv-eval/bin/python scripts/convert_to_native.py MY_DATASET
# 读 data/MY_DATASET/finetune_data.jsonl → 写 finetune_data_native.jsonl
```

**转换做的事** `[已验证]`：

- 用 `configs/prompts/sft_v13b_short.txt` 作 system prompt——与 `guava.inference.prompts` 同源，保证训练与部署 byte-for-byte 一致
- `<think>...</think>` → `reasoning_content`；`<tool_call>{...}</tool_call>` → `tool_calls`（function call 格式）
- `Task complete.` / `Task failed.` 作为终轮进 `content`
- 每轮恰好一个 tool_call，多一个就报错
- 工具签名走 `guava.tools.model_contract.tools_schema()`，与采集和 rollout 执行完全一致
- 图像按 `<image>` 占位符顺序用游标一一绑定
- 保留 `loss` 字段（turn 级 loss 掩码）

**最重要的拒绝规则** `[已验证]`：

```python
if metadata['runtime']['coordinate_frame'] != 'table_aligned':
    raise ValueError("Only newly collected table_aligned records are supported; "
                     "missing/base frame is rejected")
```
→ 坐标系不对的记录**直接拒绝，不重标注不迁移**。所以**阶段 1 就不要混入旧坐标系数据**。

> ⚠️ **Piper + Qwen3.8-27B 的关键风险**：此脚本产出的是 **Qwen3.5 native 格式**。**Qwen3.8-27B 的 tokenizer / chat template / tool-call 格式可能与 3.5 不同**，需先小样本验证转换产物能否被 Qwen3.8 的模板正确渲染，再全量转换。若不同，需按 Qwen3.8 的模板适配该脚本。`[TBD]`

### 8.4 P4 验收标准

- [ ] 过滤 manifest 无 error 项
- [ ] 人工目视复核完成，修正/剔除记录有据可查
- [ ] `convert_to_native.py` 全部通过（无 `coordinate_frame` 拒绝）
- [ ] 用 Qwen3.8-27B 模板渲染 3–5 条样本目视确认格式正确

---

## 9. 阶段 P5：SFT 微调 Qwen3.8-27B

### 9.1 ⚠️ 显存与并行策略（4B → 27B 的最大变化）

论文原配置是 **Qwen3.5-4B 全参 SFT**：8×H100 80GB、bf16、ZeRO-3、global batch 32（2×8×grad accum 2）、image-token 上限 512、3 epochs、lr 1e-5。

**换成 27B 后显存需求约 6.75×**：

| 项 | 4B 全参 | 27B 全参 | 27B + LoRA |
|---|---|---|---|
| 权重（bf16） | 8 GB | 54 GB | 54 GB |
| 梯度（bf16） | 8 GB | 54 GB | 可忽略 |
| 优化器状态（Adam fp32） | 32 GB | 216 GB | 可忽略 |
| **合计（不含激活）** | **~48 GB** | **~324 GB** | **~55 GB** |
| 8×H100 80GB（640 GB）可行性 | 宽松 | **紧张**（+激活 +ZeRO-3 通信） | 宽松 |

**建议**：

| 方案 | 适用 | 说明 |
|---|---|---|
| **LoRA / QLoRA**（推荐先跑） | 单机少卡、快速迭代 | 冻结主干，只训适配器；显存 ~55 GB；可先验证管线 |
| **全参 SFT + ZeRO-3** | 8×H100 及以上 | 保留论文一致性；需精调 `gradient_accumulation` 与激活重计算 |
| 全参 + 更多卡 | 16×H100+ | 最接近论文，但成本高 |

> ⚠️ **27B 的其他连带影响**：
> - **推理延迟上升**——论文的 7.10× 延迟优势与 66.7% token 节省是在 4B 上测的，**换 27B 后优势会缩小**，评测口径要重新说明
> - **超参可能要调**——大模型常用更小的 lr（论文 1e-5 是 4B 的），建议先扫 5e-6 / 1e-5
> - **vision encoder 与 aligner 冻结策略**——论文冻结了两者；27B 的配置需确认（是否仍是同一套 VL 结构）
> - **image-token 上限 512**——若 27B 的视觉编码器分辨率不同，需重设

### 9.2 训练配置

```bash
DATASET=/abs/path/to/finetune_data_native.jsonl \
MODEL_PATH=Qwen/Qwen3.8-27B \
OUTPUT_DIR=runs/piper-sft \
./scripts/run_sft_full.sh
```

| 参数 | 论文值（4B） | 27B 建议 |
|---|---|---|
| Visible GPUs | 8 | 8（LoRA）或 16+（全参） |
| Global batch size | 32（2×8×grad accum 2） | 维持或按显存调 |
| Image-token 上限 | 512 | 待确认 |
| 分布式 | ZeRO-3 | LoRA 可用 ZeRO-2/3 |
| Checkpoint 间隔 | 每 25 optimizer step | 同 |
| Epochs | 3 | 同 |
| lr | 1e-5 | 5e-6 ~ 1e-5（建议扫） |

> 覆盖变量见 `scripts/run_sft_full.sh` 顶部注释。

### 9.3 P5 验收标准

- [ ] 训练 loss 正常下降，无 NaN
- [ ] 每 25 step 的 checkpoint 完整落盘
- [ ] 用训练后的 checkpoint 在 1 个任务上跑通 1 episode（格式正确、能调工具）

---

## 10. 阶段 P6：仿真验证

### 10.1 评测协议（务必照做）

**必须同配置跑三条基线**，否则数字没意义：

| 基线 | 目的 |
|---|---|
| **Qwen3.8-27B 裸模型** | 测 harness 本身给多少 |
| **SFT 后** | 我们的主结果 |
| **GPT-6 Astra** | 测 gap 在哪 |

**每任务 30 trials**，与论文口径一致。

### 10.2 评测命令

```bash
# SFT 后的模型
.venv-eval/bin/python -m guava.inference.run_study \
  --provider local --models /abs/path/to/piper-sft \
  --prompt-profile sft \
  --episodes 30 --seed 42 \
  --output runs/piper-benchmark

# 裸模型基线
.venv-eval/bin/python -m guava.inference.run_study \
  --provider local --models Qwen/Qwen3.8-27B \
  --episodes 30 --seed 42 --output runs/qwen38-base

# 教师基线
.venv-eval/bin/python -m guava.inference.run_study \
  --models <GPT-6-Astra model ID> \
  --episodes 30 --seed 42 --output runs/gpt6-base
```

**关键选项**：
- `--prompt-profile sft`（短 SFT prompt）/ `long`（长数据采集 prompt）
- `--camera sideview`（仅 `shell_game`）/ `frontview`（其余）
- `--motion-speed`、`--table-frame`（见 `study_protocols.py::episode_command`）
- `--record-video` 可选，录 episode 视频

**数字口径（别混着比）** `[已验证]`：

| 评测 | 口径 |
|---|---|
| 仿真主结果 | 15 tasks × 30 trials |
| 真机 | 9 tasks × 10 trials |
| harness 消融 | 7 tasks × 15 trials |
| LIBERO-PRO | object/goal/spatial 三 suite 平均，0–1 scale |

### 10.3 判读标准

⚠️ **因为做了尺度调整，绝对数字不可直接对标论文**。正确判读方式：

| 指标 | 含义 | 目标 |
|---|---|---|
| **相对增益**（裸模型 → SFT） | **我们的主要贡献** | 对标论文的 22.2% → 87.1%（+64.9 点） |
| 扰动消融增量 | 论文最强结论 | 对标 unseen 77.1% → 90.8%（+13.7 点） |
| GPT-6 Astra gap | 上限参照 | SFT 后应接近教师 |

### 10.4 可选：GRPO 强化

```bash
CHECKPOINT=/abs/path/to/piper-sft \
NUM_GENERATIONS=8 MAX_STEPS=50 SAVE_STEPS=25 \
./scripts/run_grpo_full.sh
```

- 发布脚本覆盖 **shell game / set table / red objects in basket** 三任务
- 奖励：任务级**二值稀疏奖励**；超 16 turn 的成功轨迹每 turn 罚 0.025，上限 0.10
- 超参：每 prompt 4 rollouts、KL 系数 0.04、lr 5e-6、有效 batch 12、3 epochs
- 论文增益参考：shell game 63.3 → 90.0；red objects in basket 80.0 → 86.7

> ⚠️ 在线 GRPO 需同时拉起 SAM3 + 多个仿真 worker + vLLM rollout server + 多卡全参训练器。**27B 的 GRPO 对资源要求更高**，建议先在小任务上验证吞吐。

### 10.5 P6 验收标准

- [ ] 三条基线全部跑完，每任务 30 trials
- [ ] SFT 后相对裸模型有显著提升
- [ ] 扰动消融显示正向增益（可另训一个 no-pert 版本对照）
- [ ] 报告以**同尺度相对增益**为主口径

---

## 11. 阶段 P7：真机部署

### 11.1 真机标定（6 阶段）

**论文对"标定"只有 "calibrated" 一个词** `[已验证]`——真机侧的信息缺口要靠我们自己补。

从代码反推，Guava 实际做了三件事（`guava/tools/coordinate_frame.py`）：

```python
def measured_offset(env):
    """Simulator calibration, not a guessed or task-global constant."""
    base = env.base_wxyz_xyz()
    R = vtf.SO3(wxyz=base[:4]).as_matrix()
    if not np.allclose(R[:, 2], [0, 0, 1], atol=1e-6):
        raise ValueError('A z-only table translation requires an upright base frame.')
    return float(base[6] - env.rob.table_offset[2])   # 基座z - 桌面z
```

即：**相机外参、TCP/法兰偏移（`tcp_offset` 默认 `[0,0,0]`）、桌面高度对齐（`model_z_offset`）**。

#### 阶段 1：相机内参标定

- 标准棋盘格/圆点标定板，`cv2.calibrateCamera` 得 K、畸变系数
- ⚠️ 若用 RealSense D435（RGB-D），**深度内参与 RGB 不同**，需分别标定 + 对齐深度到彩色系

#### 阶段 2：手眼标定（相机 → 机器人基座）★最关键

按相机安装方式选 **eye-to-eye**（相机固定支架，推荐）或 **eye-in-hand**（装法兰）。

1. 标定板固定在工作台不动
2. 控制 Piper 走 **15~20 个位姿**（⚠️ **姿态要有充分旋转多样性，别只平移**）
3. 每位姿记录 `T_base2gripper`（Piper SDK 读末端位姿）+ 标定板在相机系位姿（`solvePnP`）
4. 求解得 `T_cam2base`（eye-to-eye）
5. **验证**：标定板移到新位置，用 `T_cam2base` 反算基座系坐标与实测比对，**残差应 < 3~5 mm**

```python
R_cam2gripper, t_cam2gripper = cv2.calibrateHandEye(
    R_gripper2base, t_gripper2base,   # Piper SDK 读的末端位姿
    R_target2cam,  t_target2cam,      # solvePnP 得
    method=cv2.CALIB_HAND_EYE_PARK)
```

#### 阶段 3：TCP / 法兰偏移标定

`RobotConfig.tcp_offset` 默认 `[0,0,0]`，但 Piper 夹爪装上后 TCP 在法兰前方一段距离。

- **四点法 / 六点法**：夹爪尖端触碰固定尖点，采集 4~6 个不同姿态，解算 TCP 在法兰系的平移
- 输出填进 `config.py::RobotConfig.tcp_offset`
- **同时标定夹爪闭合时的两指中心**（对应 `gripper0_right_eef` 语义）——该坐标系必须与仿真侧对齐

#### 阶段 4：桌面 / 基座坐标系统一 ⚠️ 最易踩雷

代码硬性假设：**基座 z 轴竖直 + x/y 平行桌面**，只用一个 z offset 对齐。

**Piper 上要做**：

1. 用相机采集桌面点云，**RANSAC 拟合平面** → 得桌面法向和高度
2. 检查 Piper 基座坐标系是否与桌面对齐：
   - **对齐**（正装）→ 沿用 `measured_offset`
   - **不对齐**（倾斜/侧装）→ 上面那个 `raise ValueError` 会直接崩，必须**升级成完整刚体变换**：

```python
# 不再只取 z，保留完整变换
T_base2table = compute_rigid_transform(base_frame, table_frame)  # 6-DoF
```

3. 把 `table_offset` 改成 Piper 实测桌面高度

#### 阶段 5：夹爪标定

见 §5.4 三项 P0。

#### 阶段 6：端到端验证

1. **点测精度**：模型 `get_position(obj)` vs 卷尺实测，残差目标 **< 5 mm**
2. **抓取闭环**：`grasp()` 能否稳定报 `grasped`
3. **对齐测试**：`align_down()` 后夹爪是否真竖直向下（拍照目视）
4. **放置回归**：跑 `can_in_bin` 这类简单任务看成功率

### 11.2 真机 backend 实现

harness 工具层是与仿真器无关的抽象，真机侧要实现对应 backend：

| 工具 | 真机实现 |
|---|---|
| `get_position` / `get_position_and_size` | 点云 + 标定外参；或 AprilTag/ArUco 辅助 |
| `grasp` | 抓取规划器（PCA top-down 可复用）+ Piper 可达性检查 |
| `align` / `move` / `rotate` | IK + 笛卡尔插值（可参考 `guava/robot/ik/ik_pose.py` 的 PyBullet 方案） |
| `close_gripper` / `release` | Piper CAN 力控指令 |
| `home_pose` | Piper 关节空间回位 |

> ⚠️ Piper 自带**力控**，用位置指令是浪费且不准，建议 `close_gripper` 走力控。

### 11.3 真机任务复现

**原论文真机任务与仿真不一致** `[已验证]`——是"同技能、换物体"的类比任务：

| 真机任务（项目页原文） | 对应仿真 task | 分组 |
|---|---|---|
| place all red objects into basket | `red_objects_in_basket` | seen |
| set the table by putting bowl on plate and spoon next to it | `set_table` | unseen 长时序 |
| place utensils on tray and food into basket | `bin_and_tray_simple` | unseen 长时序 |
| arrange objects from left to right by increasing size | `apple_juice_order` | seen |
| push basket to the right | `push_basket` | seen |
| close drawer | `close_drawer` | seen |
| stack the red cube on the green cube | `cube_stack_reverse` | unseen 新指令 |
| find the hidden cube under the cups and pick it up | `shell_game` | seen |
| move the hotdog away from the donut | ≈ `tomato_near_potato` | unseen 新物体 |

**设计原则**（迁移载体是"技能原语"，不是"物体"）：

- **只用仿真里出现过的技能原语**（`grasp/align/move/rotate/release/push`）
- **保持 `task_name` 在仿真与真机两侧共用同一字符串**——这是唯一能持续对齐两侧的锚点
- 物体可换、场景可换，**指令和技能原语必须一致**

**建议的真机任务文件组织**（官方未提供，自建）：

```
your_project/
├── sim/tasks/<task>.py          # 仿真：场景 + score_state
└── real/tasks/<task>.yaml       # 真机：instruction + 物体 + 判据 + trial
```

```yaml
task_id: put_objects_into_basket
task_name: "put the objects into the basket"   # ← 与仿真共用同一字符串
robot:
  type: piper
  arm: right
  gripper: piper_hand
objects:
  - name: block_red
    approx_size: [0.04, 0.04, 0.04]
scene:
  table_height: 0.0     # 已标定
  camera: head
eval:
  trials: 10            # 对齐论文真机协议
  success: <视觉判据 / 人工判分>
  sub_step_scoring: true
```

**⚠️ 最大的信息缺口**：**真机没有 success predicate** `[推断]`。仿真侧每个任务有 `score_state` 权威物理判定；真机侧论文只说每任务 10 trials 记成功率，**判定标准论文正文没给，仓库也无真机代码**。需自己定（AprilTag / ArUco / 人工标注）并写清楚。

**真机引入的、训练数据里不存在的失败模式** `[已验证]`：论文 §3.2 + Figure 8 —— 夹爪接触箱沿触发 **controller abort**（接触力超阈值导致笛卡尔碰撞反射停机）：

> "this interruption comes from the physical robot's safety controller stopping motion in response to contact. **The simulation data did not include this controller-specific failure.**"

→ 若要复现真机这部分，需**自己造对应扰动**。

**其他真机失败模式**（RoboDojo 榜单总结，可作检查清单）：
camera noise / calibration error / arm latency / **gripper slip** / unstable contact / pose offsets

### 11.4 安全机制（仿真没有，必须自建）

- 碰撞急停 / 力阈值保护
- 工作空间边界限制
- 急停按钮与中断恢复流程

### 11.5 P7 验收标准

- [ ] 标定全部完成，点测残差 < 5 mm
- [ ] 五个基础工具在真机稳定执行
- [ ] 至少 2–3 个任务完成真机复现
- [ ] **zero-shot**（不做真机微调）成功率可量化
- [ ] 记录了 controller abort 等仿真未建模失败模式

---

## 12. 阶段 P8：额外贡献（论文没做的）

### 12.1 量化 sim→real 尺寸差异

**背景** `[已验证]`：论文里**找不到任何尺寸对齐的表述**。

证据：
- 论文 §3.1 真机侧只有一句 "Franka Research 3 + 标定过的 RealSense D435"，无任何尺寸/位姿/公差对照
- 代码里仿真尺度是 robosuite 默认值：`table_full_size=(0.8,0.8,0.05)`、`table_offset=(0,0,0.8)`、`_BIN_SIZE=(0.15,0.15,0.07)`、`CanObject` randomize 的 x_range ±0.17 m
- 唯一被对齐的变量是**机械臂**（Panda ≈ FR3），且是隐含的、非显式声明
- `convert_to_native.py` 强制 `coordinate_frame == 'table_aligned'` → 真机采集时做了**桌面高度归一化**，但只对齐了坐标系原点，**没对齐尺寸**

论文自己也承认 gap：
- controller abort（仿真数据里没有的失败模式）
- 局限章节："We also observe individual tasks for which simulation performance is not higher than real-world performance."（某些任务真机反高于仿真）

**结论**：零样本 90% 是在**有 gap** 的情况下达成的，靠任务语义层面的鲁棒性，不是尺寸层面的严格一致。

**我们要补的**：把"同尺度下 sim→real 成功率差"作为独立贡献。做法：

1. 仿真与真机使用**同一套物理尺寸**的物体与桌面
2. 逐任务对比 sim 成功率 vs real 成功率
3. 报告差值分布，并标注哪些任务真机反超（对应论文观察）

> 💡 **好消息**：不用追求尺寸对齐就能拿到迁移——瓶颈在**语义抽象层**（物体引用式工具 + 闭环重规划），不在几何保真度。这解释了为什么无尺寸声明也能零样本迁移。
>
> **坏消息**：我们要改尺度时，**没有前人的对齐基准可参考**，原项目没留这份文档。缩放后能否迁移只能自己测。

### 12.2 scale-generalization 消融

**训练用小物体，测试换中等物体**。这直接对应论文核心论点（**能力绑定在技能而非物体尺寸**），比照搬 15 个任务更有说服力。

---

## 13. 完整改动清单（文件级）

| 文件 | 改什么 | 阶段 | 优先级 |
|---|---|---|---|
| `third_party/robosuite/robosuite/models/robots/manipulators/piper_robot.py` | **新建** Piper RobotModel 类 | P1 | P0 |
| `third_party/robosuite/robosuite/models/grippers/piper_gripper.py` | **新建** Piper 夹爪模型 | P1 | P0 |
| `third_party/robosuite/.../robots/piper/robot.xml` | **新建** Piper 场景资产 | P1 | P0 |
| `guava/sim/env.py` | body 名（L88-89）、`build_action` 维度（L142-145） | P1 | P0 |
| `guava/config.py` | `joint_lower/upper/rest/home_joints`（L76-84）、`tcp_offset`、`graspgen_config`（L60） | P1 | P0 |
| `guava/sim/controllers/piper_joint_ctrl.json` | **新建** Piper 控制器配置 | P1 | P0 |
| `guava/robot/ik/ik_pose.py` | URDF 路径（L50）、`[:7]` → `[:6]` | P1 | P0 |
| `guava/robot/arm.py` | `_MIN_GRASP_QPOS`、`gripper_width()`、`align_down()` | P1 | P0 |
| `guava/sim/tasks/*.py`（15 个） | `_load_model` 桌面尺寸/物体 scale/放置范围；`robots=["Piper"]` | P2 | P0 |
| `configs/*.yaml`（15 个） | `randomize` 范围、`motion_speed`、`object_aliases` | P2 | P0 |
| `guava/collection/branch.py` | 三组扰动位移常量按 k 缩放 | P2 | P1 |
| 工具层 clearance | 0.05/0.08/0.15 m 按 k 缩放 | P2 | P1 |
| `guava/config.py::LLMConfig` | `model` = GPT-6 Astra | P3 | P0 |
| `guava/inference/study_protocols.py` | `MODELS` 字典加入 GPT-6 Astra / Qwen3.8-27B | P3/P6 | P1 |
| `scripts/filter_trajectories.py` | `gripper_width_outside_0_100` 检查改 Piper 语义 | P4 | P0 |
| `scripts/convert_to_native.py` | 可能需适配 Qwen3.8 模板 `[TBD]` | P4 | P0 |
| `scripts/run_sft_full.sh` | `MODEL_PATH` = Qwen3.8-27B；显存/并行参数 | P5 | P0 |
| `configs/prompts/sft_v13b_short.txt` | 可能需按新模型调整（保持采集/部署一致） | P5 | P2 |
| 真机 backend（新建） | 工具的真机实现 + 标定文件 | P7 | P0 |

---

## 14. 风险与回滚

| 风险 | 等级 | 说明 | 缓解 |
|---|---|---|---|
| **SAM3 权限申请不下来** | 高 | 阻塞整条 pipeline | **最先申请** |
| **三/四套 venv 混装** | 高 | README 明确警告，Torch 版本冲突 | 严格用显式路径，不 `--all-groups` |
| **Piper 臂展与桌面尺寸不匹配** | 高 | 原任务布局放不下 | **先查 datasheet**，再定缩放策略 |
| **27B 显存不足** | 高 | 全参 ~324 GB，8×H100 紧张 | 先上 LoRA；或加卡 |
| **Qwen3.8 格式不兼容** | 高 | `convert_to_native.py` 产出 3.5 格式 | 小样本先验证模板 |
| 6-DoF + 平行夹爪控制差异 | 中 | OSC 需重调，精度特性不同 | P1 单独验证 |
| 缩放后绝对数字不可比 | 中 | 会被审稿人抓 | **报告同尺度相对增益** |
| 长时序任务掉分过多 | 中 | 可能掉到 40–60% | 动作数控制 6–12 步 |
| 官方权重不能直接用 | 中 | 观测分布变了（相机/工作空间/夹爪外观） | 重采数据；prompt/接口可复用 |
| **真机 success 判定标准缺失** | 中 | 论文未给 | 自己定（AprilTag/人工）并写清楚 |
| 小物体物理不稳定 | 低 | 穿透/抖动 | 调 timestep / solver iterations |
| `--max-branches` 默认 1 | 低 | 扰动样本不足 | **显式调大** |
| 命名残留 | 低 | `can_in_bin.py` 里 `self.apple` 实际指向 can 物体，`_shaped_reward` 引用 `apple_body_id` | 改任务时注意；先跑 `--dry-run` |

**回滚点**：P1 结束（Piper 能稳定抓取）与 P3 结束（有可用数据）是两个关键检查点。若 P1 无法通过，退回用 `UR5e` 验证管线可行性。

---

## 15. 时间线与里程碑

| 阶段 | 内容 | 估计 | 里程碑 |
|---|---|---|---|
| P0 | 环境 + 基线验证 | 3–5 天 | 原项目在 Panda 上跑通 |
| P1 | Piper 接入仿真 | 1–2 周 | 五个基础工具稳定，完成一次抓取 |
| P2 | 任务复用与缩放 | 1–2 周 | 15 个任务全部能产出成功轨迹 |
| P3 | 数据采集 | 算力时间（数天~2 周） | 2,000+ 轨迹，扰动占比 ≥30% |
| P4 | 清洗与转换 | 3–5 天 | native 数据集就绪 |
| P5 | SFT 微调 | 算力时间 | checkpoint 可用 |
| P6 | 仿真验证 | 2–3 天 | 三条基线对照表 |
| P7 | 真机部署 | 2–4 周 | zero-shot 成功率可量化 |
| P8 | 额外贡献 | 1 周 | 尺寸差异报告 |

> ⚠️ 时间线未含 **Piper 模型调试**与**标定返工**的 buffer。这两项在实操中最容易超期。

---

## 16. 附录

### 16.1 命令速查

```bash
# ===== 环境 =====
export MUJOCO_GL=egl
.venv-sam3/bin/python -m guava.scripts.sam3_server --port 8114 --device cuda &

# ===== 采集 =====
.venv-eval/bin/python -m guava.scripts.collect_release \
  --task <task> --trials 1 --seed 42 --max-turns 25 \
  --model <GPT-6-Astra ID> --output data/collect/<task>

.venv-eval/bin/python -m guava.scripts.collect_branches \
  --config configs/<task>.yaml \
  --baseline_dir data/collect/<task> \
  --output_dir data/branches/<task> --max-branches <N> \
  --perturbations grasp_failure object_moved_align drop_during_transport

# ===== 清洗 =====
.venv-eval/bin/python scripts/filter_trajectories.py \
  data/collect/<task> data/branches/<task> --output data/<task>-filter.json
.venv-eval/bin/python scripts/convert_to_native.py MY_DATASET

# ===== 训练 =====
DATASET=/abs/path/finetune_data_native.jsonl \
MODEL_PATH=Qwen/Qwen3.8-27B \
OUTPUT_DIR=runs/piper-sft ./scripts/run_sft_full.sh

CHECKPOINT=/abs/path/piper-sft NUM_GENERATIONS=8 MAX_STEPS=50 \
SAVE_STEPS=25 ./scripts/run_grpo_full.sh

# ===== 评测 =====
.venv-eval/bin/python -m guava.inference.run_study \
  --provider local --models /abs/path/piper-sft --prompt-profile sft \
  --episodes 30 --seed 42 --output runs/piper-benchmark

# ===== 校验 =====
python -m robosuite.scripts.check_custom_robot_model --robot Piper
```

### 16.2 关键源码索引

| 功能 | 文件 |
|---|---|
| 环境包装（reset/step/capture） | `guava/sim/env.py` |
| 任务注册表 | `guava/sim/tasks/__init__.py`（`TASKS` 字典） |
| 任务分类 | `guava/task_catalog.py` |
| 配置 schema | `guava/config.py` |
| 夹爪控制（3 处 P0） | `guava/robot/arm.py` |
| IK 求解器（URDF 硬编码） | `guava/robot/ik/ik_pose.py` |
| 坐标变换 / 标定偏移 | `guava/tools/coordinate_frame.py` |
| 相机渲染 | `guava/sim/camera.py` |
| 控制器配置 | `guava/sim/controllers/panda_joint_ctrl.json` |
| 评测协议与任务目录 | `guava/inference/study_protocols.py` |
| 扰动实现 | `guava/collection/branch.py` |
| checkpoint 回滚 | `guava/collection/checkpoint.py` |
| 数据系统提示词 | `guava/collection/system_prompt.txt` |
| SFT 短提示词 | `configs/prompts/sft_v13b_short.txt` |
| 过滤 / 转换 / 训练脚本 | `scripts/filter_trajectories.py`、`convert_to_native.py`、`run_sft_full.sh`、`run_grpo_full.sh` |
| robosuite 注册表 | `robosuite/models/robots/robot_model.py`（`REGISTERED_ROBOTS`） |
| robosuite 机器人模板 | `robosuite/models/robots/manipulators/panda_robot.py` |
| robosuite 自定义机器人校验 | `robosuite/scripts/check_custom_robot_model.py` |

### 16.3 参考来源

- Guava 论文：https://arxiv.org/abs/2606.18363 ｜ 全文：https://arxiv.org/html/2606.18363v2
- Guava 项目页：https://guava-harness.github.io/
- Guava 仓库：https://github.com/hdacnw/guava-release
- Guava-4B 模型：https://huggingface.co/AIcell/guava-v13b-qwen3.5-4b
- robosuite fork：https://github.com/hdacnw/robosuite
- RoboDojo（真机基准对照）：https://robodojo-benchmark.com/ ｜ 论文 https://arxiv.org/html/2607.04434v1
- AgileX PiPER 手册（夹爪规格）：https://www.easymanua.ls/agilex/piper/manual?p=12
- GraspGen：https://github.com/NVlabs/GraspGen
- SAM3：https://github.com/facebookresearch/sam3

### 16.4 待确认事项（TBD）

| # | 待确认 | 影响 | 建议确认方式 |
|---|---|---|---|
| 1 | **GPT-6 Astra 的确切 provider / model ID** | 采集与评测命令 | 查 provider 控制台 |
| 2 | **Qwen3.8-27B 的确切 repo ID 与 chat/tool 模板** | `convert_to_native.py` 是否需改 | 小样本渲染验证 |
| 3 | **Piper 臂展与工作空间** | 桌面缩放比例 k | 查 AgileX 官方 datasheet |
| 4 | **Piper MuJoCo / URDF 模型质量** | 仿真可信度 | 视觉与物理双重验证 |
| 5 | **27B 的 vision encoder 结构**（是否需冻结） | SFT 策略 | 查模型卡 |
| 6 | **27B 的可用算力**（决定 LoRA vs 全参） | 训练方案 | 盘点 GPU |
| 7 | **真机 success 判定方式** | 真机数字可信度 | 自行设计（AprilTag/人工） |
| 8 | **RoboDojo Piper 6 任务定义**（可选复用） | 真机任务来源 | https://robodojo-benchmark.com/doc |

---

## 17. 执行者待办清单

### 阶段 A：环境与基线（先确认原项目能跑）

- [ ] **申请 SAM3 权重权限**（阻塞项，最先做）
- [ ] clone + submodule + `setup_sam3_compat.py --check`
- [ ] 建四套隔离 venv，确认端口 8000/8114 空闲
- [ ] 跑官方权重 benchmark（15 task × 30 trials）确认 harness 无问题
- [ ] 跑 `Qwen/Qwen3.5-4B` 裸模型基线

### 阶段 B：Piper 接入

- [ ] **查 AgileX 官方 datasheet 确认臂展与工作空间**
- [ ] 找/验证 Piper 的 MuJoCo / URDF 模型质量
- [ ] 写 Piper RobotModel 类，`check_custom_robot_model.py` 通过
- [ ] 替换 Panda → Piper，重调 OSC/IK
- [ ] 定义夹爪宽度语义映射（原 0–100 整数 → Piper 毫米行程），**同步改 `filter_trajectories.py` 的 `gripper_width_outside_0_100`**
- [ ] 重标定 `align` 的 clearance 三档
- [ ] 重标 `motion_speed`
- [ ] 夹爪三处 P0 标定（`_MIN_GRASP_QPOS` / `gripper_width()` / `align_down()`）
- [ ] 验证三个基础工具稳定执行：`home_pose` / `move` / `align`
- [ ] 验证一次完整抓取

### 阶段 C：任务调整（等 B 完成后）

- [ ] 确定 Piper 桌面尺寸与缩放策略（**物体不变、桌子变小**）
- [ ] 15 个任务逐个调 `_load_model` + YAML
- [ ] 每个任务 YAML 的 `object_aliases` 覆盖所有 LLM 可能说法
- [ ] 确认任务仍在 `task_catalog.py`（且 `shell_game` 保持 sideview + 固定视觉）
- [ ] 验证每个任务都能产出至少一条成功轨迹

### 阶段 D：数据采集与训练

- [ ] 采集基础轨迹（`--max-branches` **显式调大**）
- [ ] 采集扰动分支
- [ ] 过滤 + **人工目视复核**
- [ ] 转 native 格式（确认 `table_aligned`；先小样本验证 Qwen3.8 模板）
- [ ] SFT（先 LoRA 验证管线，再决定是否全参）
- [ ] 评测：**同配置三条基线**（裸模型 / SFT / GPT-6 Astra）
- [ ] GRPO（可选，只在难任务上）

### 阶段 E：真机部署

- [ ] 六阶段标定（内参 → 手眼 → TCP → 桌面/基座 → 夹爪 → 端到端）
- [ ] 实现 harness 工具的真机 backend
- [ ] 为每个任务设计真机复现方案（物体、标定、摆放）
- [ ] 加安全机制（急停 / 力阈值 / 工作空间边界）
- [ ] 测 sim-to-real 成功率差（**这是我们补的独立贡献**）

### 阶段 F：额外贡献

- [ ] scale-generalization 消融：训练用小物体，测试换中等物体
- [ ] 量化同尺度下的 sim→real 差值

---

**文档结束**

> 本方案整合自《Guava 项目复现与改造：完整交接文档》（资料库）与《Guava 项目技术调研交接文档》（独立调研），所有 `[已验证]` 结论均可回溯至源码或论文原文。执行过程中如遇源码与本文不一致，以源码为准并回来更新本文档。
