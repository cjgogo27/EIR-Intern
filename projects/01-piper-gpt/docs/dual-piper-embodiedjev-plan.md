# 双臂 Piper 落地：EmbodiedJev（行知）项目核查 + 实操方案

> 核查日期：2026-09-23
> 项目：[FBddcz/embodied-jev](https://github.com/FBddcz/embodied-jev) — EmbodiedJev · 行知
> 你的硬件：AgileX（松灵）PiPER ×2
> 相关本地文件：`VR-dual-piper-teleop-guide.md`（遥操/采数路线，已存在）

---

## 0. 一句话结论（先看这个）

**这个仓库里没有双臂 Piper 的可执行代码。** 它只有一份设计文档
[`docs/PIPER_DEPLOYMENT.md`](https://github.com/FBddcz/embodied-jev/blob/main/docs/PIPER_DEPLOYMENT.md)，
文档自己写明：

> **这是待实施方案，尚未完成本项目的 Piper 真机闭环。** 2026-09-22 已暂停模型实验，当前只做代码与部署准备。
> ……这些名称是模块规划，**尚无可执行的真机启动命令**。

所以你的工作不是"clone 下来跑"，而是：

1. **底层（真机控制/采数）**：用松灵官方栈 + 现成社区仓库 —— 你已经有的 VR 方案就是这条。
2. **上层（GPT 规划 + Jev 选择）**：照 `PIPER_DEPLOYMENT.md` 的模块规划自己写，或者直接抄
   [`RobotKitAI/piper-astra-jev`](https://github.com/RobotKitAI/piper-astra-jev)（单臂，但是**真机 + 大模型**已跑通 8 次）。

**别把它当成一个能装就能用的双臂项目** —— 它是个 MuJoCo + Franka Panda 的仿真决策工作台。

### 硬证据：全仓库没有任何 Piper 代码

拉取 GitHub 文件树（共 **373 个文件**）后统计，"piper" 字符串只命中 **1 个路径** —— 就是那份文档本身：

```
docs/PIPER_DEPLOYMENT.md      ← 唯一命中
```

- `src/embodied_jev/` 下 26 个 `.py` **全是仿真、评测、模型适配**，没有任何 CAN / 串口 / ROS / 驱动文件
- `piper_bridge` / `piper_perception` / `piper_skills` / `piper_compare` 这四个模块名**在仓库里不存在**，只是文档里的规划
- 机器人资产目录里**只有 `assets/panda/`**，没有 Piper 的 URDF/MJCF
- 连 `physics.py`、`perception.py` 都是基于 MuJoCo 的仿真实现

**结论：`PIPER_DEPLOYMENT.md` 是"接真机的需求规格书 + 避坑清单"，不是能运行的程序。**

### 逐项判断：哪些能直接用，哪些不能

| 文档内容 | 能用吗 | 说明 |
|---|---|---|
| 单位换算表（0.001 mm / 0.001° / µm / 0–100 %） | ✅ **直接用** | 官方源码核对过，写代码时照抄，省一次飞车 |
| ROS 话题的坑（`/joint_states` 是命令入口、`/stop_srv` 阻尼下落、`/reset_srv` 掉电、`auto_enable`） | ✅ **直接用** | 这些是官方仓库的真实行为，不是推测 |
| 主从模式航空插头 / 上电顺序 | ✅ **直接用** | 照做，否则从臂失控 |
| 三个独立循环 + 响应过期 generation 机制 | ✅ **框架直接抄** | 这是真机方案的正确骨架 |
| 复用清单（5 个上游仓库 + 各自边界） | ✅ **省很多调研时间** | 每个都标了"不能照抄什么"，很有价值 |
| 四阶段验收 + 40 局评测协议 | ✅ **可直接执行** | 纪律性很好：失败不剔除、交替顺序、预算上限 |
| 模块名 `piper_bridge` 等 | ❌ **不存在** | 要自己从零写 |
| 任何启动命令 / 安装步骤 | ❌ **没有** | 文档明说"尚无可执行的真机启动命令" |
| `physics.py` 的抓取/成功判定 | ❌ **不可移植** | 那套条件（XY 误差 25 mm、速度 25 mm/s、稳定 0.4 s、末端高度 ≥170 mm）是 Panda 仿真场景的，真机完全对不上 |
| 文档里引用的"已有 Piper 工作区 / 只读 SSH 未通过" | ⚠️ **与你无关** | 那是作者自己的私有机器和路径，未公开 |

**一句话：把它当"规格书"用 —— 值；当"项目"用 —— 跑不起来。**

真正能跑的参考只有 [`RobotKitAI/piper-astra-jev`](https://github.com/RobotKitAI/piper-astra-jev)（单臂真机 + 大模型，8 次演示），
所以现实路径是：**用 `piper-astra-jev` 打通单臂真机，用这份文档的规格和协议扩成双臂。**

---

## 1. 项目到底是什么

| 项 | 实际内容 |
|---|---|
| 定位 | 具身**决策**实验工作台（观察 → 决策 → 执行 → 反馈） |
| 机器人 | **MuJoCo + Franka Panda**（仿真，不是 Piper，不是真机） |
| 任务 | 搬运入盘 / 方块堆叠 / 越障搬运 |
| 接口 | TypeSafe Jev、OpenAI 兼容 API、Claude 原生、本地 MiniCPM5-2B、结构化决策 API |
| 前端 | 浏览器页面，模型对比、轨迹回放、费用/延迟统计、JSON 导出 |
| 许可 | MIT（Panda 资产 Apache-2.0） |
| 规模 | stars ≈176、forks 6，非常新的个人项目 |

**它真正的价值不是机器人，是"决策层的评测脚手架"**：候选动作协议、概率门槛、
逐局计量（请求数/token/延迟/费用）、成功判定与录像回放。真机部分要自己接。

跑起来的门槛很低（无硬件、无 Key 也能跑规则基线）：

```bash
git clone https://github.com/FBddcz/embodied-jev.git
cd embodied-jev
py -3.11 -m venv .venv        # Windows
.venv\Scripts\Activate.ps1
python -m pip install -e .
npm ci && npm run build
embodied-jev serve --port 8090    # → http://127.0.0.1:8090
```

---

## 2. 你有双臂 Piper，应该走哪条路？

先想清楚**你要的是什么**，三条路的差别很大：

| 你的目标 | 走哪条 | 说明 |
|---|---|---|
| **A. 采数据 → 训 VLA（ACT/openpi）** | 你已有的 `VR-dual-piper-teleop-guide.md` 路线 A/B + [`Piper-Dual-Teleop`](https://github.com/ZhiruiLv/Piper-Dual-Teleop) / [`piper-aio`](https://github.com/innovator-zero/piper-aio) | **不要用 embodied-jev**，它跟这个目标无关。你已经把这条路调研完了 |
| **B. 真机 + 大模型决策（GPT 规划、Jev 选动作）** | 抄 [`piper-astra-jev`](https://github.com/RobotKitAI/piper-astra-jev) 起步，再按 embodied-jev 的 `PIPER_DEPLOYMENT.md` 扩成双臂 | 最接近你截图里说的"双臂 Piper 真机方案" |
| **C. 纯决策层研究/评测（不碰真机）** | 直接跑 embodied-jev 仿真 | 想验证"Jev 选择是否省费用/省时间"，仿真就够 |

如果目标是 B（我猜是），下面就是具体做法。

---

## 3. 双臂 Piper 真机落地：分四个阶段

**核心原则：先单臂、先确定性技能、最后才上模型。** 一上来就双臂 + 云端模型 = 出问题无法归因。

### 阶段 0 · 无力矩、不发运动命令（约 1–2 天）

目标：**能看、能读、能拒绝非法命令，但绝不动。**

- [ ] 清点：OS/内核、Python、ROS 版本（官方 Piper ROS 分支是 **Ubuntu 20.04 / ROS Noetic**，别假设有 ROS 2）
- [ ] 两条臂各自挂到**可辨认的** USB-CAN 通道
- [ ] 相机标定：内参、深度单位、相机→桌面、桌面→左右基座、法兰→TCP
- [ ] 离线回放观测；虚拟硬件检查单位换算、限位、过期响应、乱序响应
- [ ] **把 `set_up()` 拆成"只读连接"和"显式使能"两个操作**

进入阶段 1 的条件：没有隐式使能；可重复回放；非法命令被拒绝。

### 阶段 1 · 单臂空载（约 2–3 天，现场操作者在场）

- [ ] CAN 命名稳定化：`ethtool -i canX` 查 bus-info，写进 `can_config.sh` 的 `USB_PORTS`
      - **不做这一步 → 重启后左右臂互换 → 两臂互撞**
- [ ] 空载低速已知点跟踪（平移 ≤20 mm/s，接近物体 ≤10 mm/s）
- [ ] 主动注入故障：暂停、断网、进程退出、反馈超龄、急停
- [ ] 验证夹爪停止行为
- [ ] 确认左/右臂映射

进入阶段 2 的条件：实测轨迹误差、延迟、停止距离可接受。

### 阶段 2 · 单臂单物体（约 1 周）

两个任务，先确定性技能，再接 GPT，最后接 Jev：

| 任务 | 布置 | 成功标准 |
|---|---|---|
| **A：推软块到目标区** | 单臂；5–7 cm 轻质软块；约 15 cm 目标区；初始距离约 10 cm | 软块完整进入目标区，臂退出，稳定 2 s |
| **B：方块放进低边托盘** | 单臂；约 4 cm 不反光轻块；约 20 cm 低边托盘 | 方块在托盘内稳定 2 s，夹爪释放并退出 |

技能分解：`接近 → 侧面接触 → 短推 → 退出` / `顶抓 → 确认夹持 → 低高度搬运 → 放下 → 退出`
（尺寸按实际夹爪开口和相机误差调整；先固定物体姿态，再加位置扰动）

**不要**用抽屉、微波炉、反光件、精密插接、双臂交接做第一项真机任务。

### 阶段 3 · 双臂（约 1–2 周）

**每次只增加一种协调因素：**

1. 分区**交替**（左右工作区不重叠）
2. 分区**并行**
3. 桌面**中转**（左臂放中转垫→退出→右臂取走）
4. 空中直接交接 —— 另立阶段，先别碰

第一个双臂任务：**两臂各自把软块放进各自托盘**。

---

## 4. 双臂必须踩准的接口细节（照抄，别重新踩坑）

这些都是官方源码核对出来的，写错会直接飞车或单位错 1000 倍：

### 4.1 单位（最容易错）

| 量 | SDK 单位 | 换算 |
|---|---|---|
| XYZ | **0.001 mm** | `位置_m × 1e6` → 0.1 m = `100000` |
| RX/RY/RZ | **0.001°** | `角度_rad × 180/π × 1000` → 90° = `90000` |
| 关节角 | **0.001°** | `角度_rad × 180/π × 1000` |
| 夹爪开口 | **µm** | `0.05 m` → `int(0.05 * 1e6)` |
| `MotionCtrl_2` 速度 | **0–100 百分比**，不是 m/s | 几何限速和驱动百分比**都要**管 |

> ⚠️ `control_your_robot` 的 `get_state()` / `set_position()` 把平移和欧拉角用**同一个缩放**，
> 违背它自己声明的 m/rad 接口。**不要直接抄它的运动学部分。**

### 4.2 CAN 与写入者

- **每条臂同一时刻只允许一个进程写 CAN。** 用文件锁或进程架构保证。
- 双臂 CAN 命名要稳定（见阶段 1）。
- 主从模式下：主臂持续发 `0x155/0x156/0x157/0x159/0x151`，
  **从臂要脱离主臂单独用 SDK 控制，必须先拔掉主臂的航空插头**，否则从臂失控。
- 上电顺序：**先给从臂上电，再给主臂上电**，等几秒。

### 4.3 官方 ROS 话题的坑

| 坑 | 实情 |
|---|---|
| `/joint_states` | **是运动命令入口**，不是反馈 |
| `/joint_states_single` | 才是关节反馈 |
| `auto_enable=true` | 默认 launch 里是 true，**必须改成显式配置** |
| `/stop_srv` | 阻尼下落，**不是**普通暂停 |
| `/reset_srv` | **掉电**下落 |
| `ResetPiper()` | 明确会失电 |

→ 桥接层**不能**把 `/stop_srv`、`/reset_srv` 直接映射成"暂停"。

### 4.4 别照抄的初始化副作用

`piper-astra-jev` 的 `Arm()` 构造器会激活 CAN 并**可能重设第 3 关节零位**、重置臂和夹爪；
`close()` 会折叠再断使能。这些**不能**作为你项目的默认初始化/退出行为。
它的 `holding()` 本质是"闭合指令 + 开口阈值"，**不是力传感器**。

---

## 5. 三个独立循环（真机与仿真的本质差别）

模型等待时机器人怎么动 —— 这是真机方案的关键设计：

```
循环 1：相机 + 关节/夹爪反馈采集        （连续）
循环 2：本地执行                        （目标 50 Hz）
循环 3：远程模型推理                    （网络，不阻塞 1 和 2）
```

规则：

1. **每次只接受一个短段**，初始建议每段 ≤10 mm 或 ≤0.5 s，先到者结束
2. 到达端点**立即保持**，不沿原方向外推
3. 等下一次 API 时，**只完成仍有效的当前短段，随后保持** —— 不要为了掩盖延迟一直动
4. **区分响应过期和执行过期**：响应绑定 `episode_id / generation / observation_id / candidate_set_id`；
   暂停、重置、目标丢失后旧响应**作废**；返回后要用最新观测重新检查候选适用条件
5. **本地停止覆盖全部执行器**：反馈超龄、驱动故障、目标出界、跟踪丢失、夹爪异常、人工停止
   → 清空动作队列 → 进入设备已验证的保持状态。**不自动打开夹爪**
6. **失联时不等云端**：看门狗独立于模型线程，模型崩溃/断网/迟到响应都要在离线阶段注入验证过
7. **物理急停独立存在** —— GPT、Jev、软件看门狗都不能替代它

> Jev-as-Policy 的 3 秒命令、14 cm/s 仿真速度**不能直接移植到真机**。

---

## 6. 代码模块规划

建议新增（名称来自 `PIPER_DEPLOYMENT.md`）：

| 模块 | 职责 |
|---|---|
| `piper_bridge` | 驱动、状态、单位转换、单一写入者、看门狗 |
| `piper_perception` | 标定、目标跟踪、深度对齐、置信度/遮挡记录 |
| `piper_skills` | 有界短段、执行条件、接触/抓住判定 |
| `piper_compare` | 纯 GPT vs GPT+Jev 双模式与计量 |

观测 → 决策 → 校验 → 执行的数据流：

```
RGB-D / 关节 / 夹爪反馈 → 共享状态与目标跟踪
                              ↓
                    GPT-6：视觉理解 + 技能计划
                              ↓
                    代码生成有界短动作候选（2–3 个）
                              ↓
        ┌─────────────────────┴─────────────────────┐
   纯 GPT-6 组                              GPT-6 + Jev 组
        └─────────────────────┬─────────────────────┘
                    本地校验 / IK / 限速
                              ↓
                    机器人旁连续控制（50 Hz）
                              ↓
                          闭环回观测
```

**关键点：候选坐标由代码算，不由模型生成。** 两组唯一的差别是"谁来做选择"。

**Jev 的正确用法**：验证"物体是否推进""是否值得换接触点""是否要新画面"，
**不要**用额外模型调用包装确定性算术（XYZ 误差符号自己算就行）。

**高层 GPT 的调用时机**：首次见场景、目标丢失、计划失效、恢复后。
短段结束再调选择器，**不要每个控制周期请求 API**。

---

## 7. 评测协议（冻结后才计成绩）

- 开发局：每任务 2 位置 × 2 模式 = **8 局**（仅调试）
- 正式：每任务 10 个**新**位置 × 2 模式 = **40 局**
- 每对用放置模板复原相同物体姿态，记录实际初态误差
- **交替先后顺序**，避免一组总在相机/网络状态更好的时段运行
- 起步上限：每局 **600 s / 最多 6 次视觉规划 / 20 次选择 / 3 美元**

必报数据：成功率（失败与人工介入**不剔除**）、总时间（含 API 等待与恢复）、
总费用（实际模型版本+计费来源+日期）、请求/token/延迟 p50/p95、
控制质量（周期抖动、反馈/图像年龄、过期响应丢弃数、限位/停止、夹爪异常）、
物理结果（物体位移、最终目标误差、掉落、录像）。

**模型决策失败原样计分。** 正式比较不靠"重复到成功"挑最好的一局。

---

## 8. 今天就能做的三件事

1. **先跑仿真看它值不值得接**
   ```bash
   git clone https://github.com/FBddcz/embodied-jev.git
   cd embodied-jev && py -3.11 -m venv .venv && .venv\Scripts\Activate.ps1
   python -m pip install -e . && npm ci && npm run build
   embodied-jev serve --port 8090
   ```
   开 http://127.0.0.1:8090 → 选任务 → 保持"规则基线" → 运行实验。零 Key 零费用。

2. **读三个文件**，决定要不要投入：
   - [`docs/PIPER_DEPLOYMENT.md`](https://github.com/FBddcz/embodied-jev/blob/main/docs/PIPER_DEPLOYMENT.md)（你截图里说的那个方案，全文）
   - [`piper-astra-jev` README](https://github.com/RobotKitAI/piper-astra-jev)（真机 + 大模型，8 次演示，含 safety.py 和抓取判定逻辑）
   - [`piper_sdk/asserts/double_piper.MD`](https://github.com/agilexrobotics/piper_sdk/blob/master/asserts/double_piper.MD)（官方主从双臂+单位）

3. **在真机上做阶段 0**：只读连接 + 标定，**一行运动命令都别发**。
   同时把 `set_up()` 的隐式使能拆掉。

---

## 9. 环境备注

- 本机 `git` 走本地代理 `127.0.0.1:7897`，之前该代理不可用导致直连 GitHub 失败
  （见 `VR-dual-piper-teleop-guide.md` 末尾）。克隆前先确认代理或改镜像源。
- 本机当前 **未安装 `piper_sdk`**（`ModuleNotFoundError`）。真机工作要在**臂旁边的 Linux 主机**上做，
  不是这台 Windows。
- 本机是 Windows + 中文用户名，`piper_sdk` 的 CAN 依赖（python-can + socketcan）只在 Linux 下可用。

---

## 10. 联网核查：有没有"双臂 Piper + LLM + Jev"跑通的方案？

**核查日期：2026-09-23**

### 直接结论

| 问题 | 答案 |
|---|---|
| 双臂 Piper + 大模型（LLM/VLA）**真机**跑通？ | ✅ **有，多个** |
| Jev + **真机**机械臂跑通？ | ✅ **有，但不是 Piper 双臂** |
| Jev + 双臂 Piper，三者齐备？ | ❌ **没有** |
| Jev + LLM 分层（LLM 规划 + Jev 选择）真机端到端？ | ⚠️ **框架有了，端到端结果未公开** |

### 系统性核查证据（不只是搜索印象）

- GitHub 搜索 `piper dual arm`（601 个结果）→ 靠前仓库中无 Piper+Jev
- GitHub 搜索 `jev robot arm`（167 个结果）→ 靠前 18 个仓库里 **"piper" 出现 0 次**
- `robokrunch/awesome-jev` 官方 curated 列表 + 中文行业综述逐一核对
- `FBddcz/embodied-jev` 的 4 个 fork 全是纯 fork，**无人实现 Piper**

### A. 双臂 Piper 真机 + 大模型 —— 已跑通

| 项目 | 真机？ | 模型 | 结果 |
|---|---|---|---|
| [agilexrobotics/openpi-agilex](https://github.com/agilexrobotics/openpi-agilex) | ✅ | **π0.5**（官方 AgileX 发行版） | config `pi05_aloha` 明确标注 **"cobot_magic, 3 cameras and 2 arms"**；另有双臂 Pika 配置；提供 `aloha_inference-joint-ros2.py` + `piper_FK/IK-ros2.py` |
| [piper-dual-arm-act-towel-folding](https://github.com/dk2472780158-ctrl/piper-dual-arm-act-towel-folding) | ✅ 左 `can1` 右 `can0`，3×640×480 | **ACT** + LeRobot + gRPC 异步推理 | **10/10 连续试验**（一次不间断录像）；120 条真机演示 / 85,187 帧；30 Hz；完整安全层 |
| [piper-dual-arm-smolvla-towel-folding](https://github.com/dk2472780158-ctrl/piper-dual-arm-smolvla-towel-folding) | ✅ 同一台 | **SmolVLA**（SmolVLM2-500M + action expert） | 一键 750 步折毛巾 **`status=0`**；ACT 安全基底 + SmolVLA 连续 authority 混合（≤0.9） |
| [MINT-SJTU/Evo-RL](https://github.com/MINT-SJTU/Evo-RL) | ✅ | 真机 offline RL | 在 SO-101 与 AgileX PiPER 上开源 |

> SmolVLA 那个仓库的安全设计值得直接抄：修正幅度 ≤0.15 rad、slew ≤0.02 rad/step、
> **夹爪永不由 VLA 控制**、最终指令再过一道全局低通。这就是"VLA 只做 shaping、不夺权"。

### B. Jev + 真机机械臂 —— 已跑通，但都不是 Piper 双臂

| 项目 | 真机 | Jev 角色 | 结果 |
|---|---|---|---|
| [alee792/robojev](https://github.com/alee792/robojev) | ✅ **Trossen WidowX（单臂）** | **Jev 就是 policy**，10 Hz | 9 次完整 pick-move-place，无人值守；**783 次 Jev 请求（765 生效）**，中位延迟 138 ms；两次失败自恢复 |
| [RobotKitAI/piper-astra-jev](https://github.com/RobotKitAI/piper-astra-jev) | ✅ **单臂 Piper** | Jev 选择（run 2–8）/ GPT-6 Astra（run 1） | 8 次演示；Grounding DINO / SAM 3 本地感知 |
| `robo-harness`（[行业综述](http://www.woshipm.com/ai/6467701.html)） | ✅ SO-101 + LeRobot | Jev Choice / Critic 模式 | Choice 14.2 s 完成 5 个动作；**Skill 层 209 动作抓取只在仿真跑通**，真机抓取受树莓派降频等影响，两次排障用的是规则策略 → 作者自己说不算数 |
| [rokbenko/quackd](https://github.com/rokbenko/quackd) | ✅ SO-101 等 | **LLM brain + Jev 决策层**（正是你要的分层） | Astra 驱动真机 SO-101 有记录；**Jev Stepper 已实现，但"真 Jev API + 真 SO-101"端到端结果未公开** |

⚠️ 注意 [robokrunch/jev-physical-ai](https://github.com/robokrunch/jev-physical-ai) 看着像"Jev 机器人"，
但它 README 明确写 **"No real robot hardware"** —— 内容是仓库 fleet 文本 triage，别被名字骗了。

### C. Jev + 机器人（**仿真**）—— 很多

`openroboto-ai/jev-robot-control`（xArm7 MuJoCo）、`YuanKJing/Jev-as-Policy`（MuJoCo）、
`shapsider/OmniJev`（MuJoCo）、`jev-drone`（Skydio X2 MuJoCo）、
`jev-robotics-demo`（Panda + Allegro MuJoCo）。**都不能算真机验证。**

### D. 所以要拿到"双臂 Piper + Jev"，只有一条现实路径：拼装

每一块都已经有人跑通了，缺的只是"把它们缝在一起"：

```
底层真机栈   ← piper-dual-arm-act-towel-folding / openpi-agilex（双臂 Piper + CAN + 相机 + 安全层）
   ↓
候选生成     ← 代码按几何生成 2–3 个有界短段（不要模型生成坐标）
   ↓
选择层       ← 换成 Jev，接法照 piper-astra-jev 或 robojev（它们已经验证过 Jev 真机接法）
   ↓
（可选）规划层 ← LLM 做技能计划，照 quackd 的分层；VLA 可作候选源，照 INTEGRATION_ROADMAP
```

**这跟 `PIPER_DEPLOYMENT.md` 规划的是同一个架构** —— 区别是：那份文档没实现，
而上面这些仓库**已经分别把每一块实现了**。所以不要再等 embodied-jev 补 Piper 代码，
直接组合现成的更快。

### 一句话提醒

VLA 和 Jev 的职责不同：**VLA 出候选，Jev 选候选**（`INTEGRATION_ROADMAP.md` 也这么说）。
如果你打算上 VLA，Jev 适合做"继续 / 重新观察 / 拒绝执行"的判断；
只有一个动作块时，**不能声称做了轨迹优选**。

---

## 11. 有 Astra API + Jev API，能不能跑通双臂 Piper 真机？

### 结论

**能，但 API 大约只解决了 10% 的工作量。** 有 Key 不等于有真机系统 ——
API 给的是"选动作"和"出计划"，而真机要的是**驱动、标定、感知、几何、安全、调度**。

**正面证据**：这件事的架构已经被验证过了 ——
[`piper-astra-jev`](https://github.com/RobotKitAI/piper-astra-jev) 用 **Astra + Jev 在真机单臂 Piper 上跑了 8 次演示**。
所以"LLM 规划 + Jev 选择 + 真机 Piper"这条路是通的，你不需要怀疑可行性，需要的是把缺的几层补齐。

### 你还需要自己写的六件事

| 层 | 必须自己写？ | API 能替代吗 |
|---|---|---|
| **驱动层**：CAN 通信、单位换算、单写入者、看门狗 | ✅ 必须 | ❌ 完全不能 |
| **标定层**：相机内参、深度对齐、桌面→左右基座、法兰→TCP | ✅ 必须 | ❌ 完全不能 |
| **感知层**：检测 / 分割 + 深度→三维坐标 + 跟踪 | ✅ 必须 | ⚠️ **部分**。Astra 能读图做语义理解，但**抓取需要毫米级三维坐标**，这个它给不了 |
| **候选生成**：按几何算 2–3 个有界短段 + IK | ✅ 必须 | ❌ 必须由代码算（不能让模型生成坐标） |
| **安全层**：关节限位、步长/跟踪误差校验、反馈超龄、急停联动 | ✅ 必须 | ❌ 完全不能 |
| **执行调度**：三循环 + 响应过期作废 + 短段端点保持 | ✅ 必须 | ❌ 完全不能 |

**感知那一条最容易低估**：Astra 看图能告诉你"那是杯子"，但告诉不了你夹爪该去哪个 `(x,y,z)`。
`piper-astra-jev` 是另配 Grounding DINO / SAM 3 + 深度才拿到坐标的。所以你还是得有本地感知。

### 双臂比单臂额外要做的

1. **左右 CAN 命名稳定化**（`ethtool -i canX` 查 bus-info 写进配置）—— 不做则重启后左右互换会互撞
2. **公共桌面坐标系** + 每臂占用区域 + **整臂扫掠范围检查**（不只是查两个 TCP 的间距）
3. **双臂调度**：交替 → 并行，共享区互斥
4. **故障联动**：一臂停下时另一臂怎么处理

### 一个必须先接受的设计约束：Astra 不能进闭环

这是有实测数据的，不是理论担忧：

| 证据 | 数字 |
|---|---|
| quackd 用 **GPT-6 Astra 驱动真机 SO-101** 挥手 | 总耗时 **78.8 s**，其中 **62.1 s 在等 Astra 返回**，机械臂实际运动只有 **12.2 s** |
| Jev 决策延迟 | 中位 **~138 ms**（robojev 真机 783 次请求实测），官方标称 70–500 ms |

→ **Astra 单次调用数秒级，只能低频调用**（首次见场景 / 目标丢失 / 计划失效 / 恢复后）。
**闭环里的高频选择必须交给 Jev。** 这正是 `PIPER_DEPLOYMENT.md` 说的"不在每个控制周期请求 API"。

### 最小可行路径（**先单臂，别一上来就双臂**）

1. **第 1 步**：fork [`piper-astra-jev`](https://github.com/RobotKitAI/piper-astra-jev) —— 它已经证明单臂 Astra+Jev 真机可行。
   但**先修它的三个已知副作用**：`Arm()` 构造器会激活 CAN 并可能重设第 3 关节零位；
   `close()` 会折叠再断使能；初始化会 `EnableArm`。这些不能作为你的默认行为。
2. **第 2 步**：把标定做扎实。它的手眼标定允许约 **10 mm 残差**，`holding()` 本质是
   "闭合指令 + 开口阈值"而**不是力传感器**。先记录真实误差，再据此选物体尺寸和目标区。
3. **第 3 步**：单臂跑通"推软块"和"方块入托盘"，再上 Astra + Jev。
4. **第 4 步**：接第二条臂。安全层直接参考
   [`piper-dual-arm-act-towel-folding`](https://github.com/dk2472780158-ctrl/piper-dual-arm-act-towel-folding) 的实测参数：
   起始位姿校验 0.15 rad / 0.02 m、单指令步长 0.10 rad / 0.01 m、跟踪误差 0.35 rad / 0.03 m、
   夹爪 clip 到 [0, 0.08] m、**绝不下发 disable**（防止掉载）。

### 现实预期

- **"有 API 就能跑"是最常见的误判。** API 是少数、廉价、容易的部分。
- 真正的时间花在：CAN 打通 + 标定 + 感知 + 安全 + 双臂协调。
- 照上面路径走，**单臂 2–3 周、双臂再加 1–2 周**是偏乐观但不算离谱的估计（已有可用参考代码的前提下）。
- 别跳过阶段 0：**先用只读连接 + 标定，一行运动命令都别发。**
