# 06 · 半身人形 Enpire（ENPIRE × 天行者 EHR21G）

把 NVIDIA [ENPIRE](https://github.com/NVlabs/ENPIRE)（agentic robot policy self-improvement）改造成 **EICaP / Experiment Workspace** 工作台：一台服务器同时服务 **PiPER 真机** 和 **天行者二号 EHR21G 半身人形仿真**（ROS 2 Humble + MuJoCo + MotionStream）。

## What was added on top of ENPIRE

| 入口 | 机器人 | 状态 |
|---|---|---|
| `/` | 环境与机器人选择器 | ✅ |
| `/simulation/` → 天行者二号 | EHR21G（MuJoCo） | ✅ 反馈 + 模式服务 + 低幅探针 |
| `/real/` → PiPER | AgileX PiPER 真机 | ✅ 只读观测 / 预检 / 运动授权 |
| `/real/piper/` | 原 Piper 工作台 | ✅ |

- **统一入口** `tools/serve_ehr21_workbench.py`：复用 `piper/web/server.create_app` 再挂 EHR21 路由；不支持的组合显式置灰。
- **Piper 真机栈**（`enpire/env/forge/piper/`，125 文件）：SocketCAN `can_follower` + 官方 `piper_sdk`；读用 `PiperReader`（故意 `piper_init=False`），写用 `GuardedJointExecutor`；安全链 `watchdog / health / joint_policy / floor / droop / motion_status / recovery`；Orbbec Gemini ×2 + SAM3(6767) + Qwen3-VL-8B(8402)；cuRobo 0.8.0。
- **EHR21 适配层**（`enpire/env/forge/ehr21/`，17 文件）：进程管理器（锁 + 只杀自己拥有的 launch，固定 `hardware:=false`、`robot_variant:=ehr_half_gripper`、`ROS_LOCALHOST_ONLY=1`、`ROS_DOMAIN_ID=87`）、JointState 只订阅不发布、模式服务、MotionStream 收发。

## EHR21G details

| 项 | 结果 |
|---|---|
| 资源 | 63 个 URDF/MuJoCo mesh 全部存在；17 核心关节 + 2 夹爪 + 2 颈 = 21 槽，与 MotionStream 顺序一致 |
| 模式 | `QUERY=0 / STILL=1 / READY=2 / STAND_JOF=10`；READY→STAND_JOF 实测通过 |
| 反馈 | 只收 `TYPE_FEEDBACK=254`，6 个 21 槽数组；掩码值不补 0；夹爪 17/18 槽是 **0 关 1 开**的归一化值 |
| 下发 | 只发 `REALTIME=1`、`timestamp_ns=0`、完整数组、恰好一个位置掩码；振幅上限 **臂 1°、夹爪 0.05** |
| 实测 | 左肘 1°/6 s 往返 **321 帧**，STOP 确认；实际角范围 ~0.796°，回程误差 ~−0.365°；左夹爪 +0.03 往返 0.4981–0.5271 |
| 测试 | 10 个单测 + 17 个配置/协议测试 |
| 未做 | 规划、抓取、任务执行、虚拟相机、TCP 标定 |

⚠️ **缺左右抓取 TCP**：`l_arm_l7` / `r_arm_l7` 只到臂末端，夹爪中心 TCP 没有定义，两份厂商 PDF 都没有。不要从法兰名字猜。

## Quick start（Ubuntu 22.04）

项目父目录必须有 `.bootstrap/`（`start_workbench.sh` 会 `source ../.bootstrap/activate.sh`）。

```bash
export SETUPTOOLS_SCM_PRETEND_VERSION_FOR_NVIDIA_CUROBO=0.8.0
uv python install 3.11
uv sync --locked --python 3.11 --extra cap --extra vision --extra vlm \
  --extra control-piper --extra camera-orbbec --extra experiment-ui --extra planning-local
.venv/bin/enpire --version
bash tools/start_workbench.sh        # http://127.0.0.1:18734
```

`uv sync` 会**替换**环境，extras 必须一条命令全给。视觉服务另起：

```bash
bash outputs/deployment-ubuntu22/start-runtime.sh   # 工作台 + SAM3 + Qwen
```

## Layout

```
enpire/env/forge/piper/   Piper 真机栈（控制/安全/任务/Web）
enpire/env/forge/ehr21/   EHR21 适配（launcher / ros_motion / motion / workbench / scene / cameras）
enpire/env/docs/          ENPIRE 文档（REAL_WORLD_WORKFLOWS / PIPER_MOTION_RUNTIME / PIPER_MIGRATION …）
tools/                    工作台入口、EHR21 state bridge、启动脚本
outputs/ehr21-adaptation/ ADAPTATION_NOTES.txt（两阶段适配全过程与遗留问题）
outputs/deployment-ubuntu22/ DEPLOYMENT_REPORT.txt + 启动脚本（已去掉 models/artifacts 与 18 MB 运行日志）
configs/                  piper_station.yaml、ehr_half_gripper.yaml、厂商 README/run.sh
```

## Status / gaps

- 工作台四个页面 200；EHR21 仿真 Start/Stop、模式切换、探针 Pause/Resume/Stop 都验证过。
- 真机未接：`can0 DOWN`，站点要 `can_follower`；SAM3/Qwen 默认不启动。
- 本地副本（本仓库）是代码快照，**不能在 Windows 上跑**：SocketCAN / Orbbec Linux SDK / ROS 2 / cuRobo CUDA。
- 完整 40 GB 运行环境（.venv、models、两套视觉 venv、ROS 二进制）在服务器上，按 `outputs/deployment-ubuntu22/DEPLOYMENT_REPORT.txt` 重建，不要上传。

## Docs

- `docs/ENPIRE_真机部署与本地副本说明_20261120.md` — 服务器目录、启动命令、控制链路、本地副本含/不含清单、恢复步骤
- `outputs/ehr21-adaptation/ADAPTATION_NOTES.txt` — EHR21 适配全过程与验证数据
- `outputs/deployment-ubuntu22/DEPLOYMENT_REPORT.txt` — Ubuntu 22.04 部署实测（CUDA / cuRobo / SAM3 / Qwen 版本与验证）
