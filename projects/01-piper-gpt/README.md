# 01 · Piper GPT（Guava × AgileX PiPER）

把 [Guava](https://github.com/hdacnw/guava-release)（前沿 VLM 通过工具调用操作机器人）从 Panda 仿真迁到 **AgileX PiPER 单臂**，并打通真机：仿真接入 → 真机适配层 + 控制面板 → 20-case 证据 → 抓取实验。

## Status

| 层 | 结果 |
|---|---|
| 工具级（仿真 + 真机同源） | 关节跟踪 0.0013 rad；`move` 带内误差 0.6 mm；`grasp` 返回 `grasped`、宽 52.2 mm；`lift` 108–111 mm；`release` OK |
| 仿真任务级 | `can_in_bin` **0/2**：模型请求 y=−0.26，罐子实际 y≈0，move 落空 24–93 mm |
| 15 任务 × 30 trials | base 143/450（31.8%）vs SFT 124/450（27.6%），**−4.2 pp** |
| 真机 | 11 个任务目录、43 回合 **0 成功**；单次 13:43 实测 move 5/5、落点 0.42 mm；约 2/5 工具动作被几何安全门拒 |
| 标定 | **失效**：顶视相机 10-25 被碰约 13°，测量偏高 ~85 mm |

## Layout

```
src/control_panel/    真机适配层 + 面板（real_io.py / manager.py / server.py / catalog.json / deployment.json）
src/patches/          把 Panda 换 Piper 的补丁与审计（piper-integration / move-failure-feedback / align-downward-cap）
src/guava_src/        Guava 关键源码平铺（42 文件，免 clone 阅读）
src/guava_local/      Piper 改造过程树 + PIPER_APPLY.md / PIPER_LIMITS.md
docs/                 Guava 复现交接、Piper 全流程方案、部署执行简报、真机审核、相机位移复核
evidence/20case/      20 场景审计（README / CLAIM_EVIDENCE_MAP / CASE_AUDIT / 15-task 对拍）
evidence/piper_logs/  抓取基线 O（静态 30/30、动态 10/20、关节空间收敛失败）
evidence/runs_grip_check/  2026-09-24 的 12 个真机 grip-check run（summary/transcript）
```

## Quick start（真机面板）

Ubuntu 22.04 + SocketCAN（`can_follower`，1 Mbaud），Orbbec Gemini ×2，SAM3 在 18219。

```bash
cd src/control_panel
python server.py --port 18733 --deployment deployment.json --runs runs
# 浏览器打开 http://127.0.0.1:18733
```

要点：

- 页面打开 ≠ 连接；「在线连接」只给反馈和双相机快照，**任何运动都要过预检 + 显式授权**。
- `deployment.json` 钉死了 `adapter_hashes` / `hardware_hashes` / `reference_manifest_sha256`；改任何 adapter 文件都要重算三把 hash，否则 `readiness=false`。
- `reference/**` 是冻结的 Guava 源码，改了会被 `verify_reference` 拒绝。

## Before you run the robot

1. **重做标定**（6 步：内参 → 手眼 → TCP → 桌面 RANSAC → 夹爪 → 端到端点测；验收 6 个 ROI 的 z 偏差 <5 mm）。
2. 按 `docs/真机审核报告_20261019.md` 修 5 个安全门 P0（起点位姿也进碰撞预检、碰撞只拒不改、self-filter 15 mm < 包络 20 mm、相机预览独占 CAN 锁、home_pose 与夹爪互锁）。
3. 用 `docs/real_robot_handoff_20261104.md` §4 的 8 项清单逐条打勾。

标定完成前只允许「链路连通性试跑」，数据一律不计入结果。

## Known traps

- `src/patches/piper-integration.patch.py` 从干净上游重放会得到坏树（`parents[3]`/`parents[4]`、`TABLE_TOP_Z`、kp 4000 只修在服务器工作目录）。
- provider 口径混乱：真机 `gpt-6-astra`（juapi.net），早期 runs 用 jucodex.com。
- `guava/README.md`、`02_相机与标定.md` 等在原工作区是 0 字节占位，未收录。
- 历史上 17 次无 traceback 静默退出，伴随相机 USB 重枚举。

## Docs

- `docs/Guava项目交接文档.md` — Guava 复现总文档（论文数字、15 任务定义、7 种扰动、venv 坑）
- `docs/Guava-Piper全流程实现方案.md` — P0–P8 实施路线
- `docs/Guava部署执行简报.md` — 7,668 行滚动执行日志（最全现场记录）
- `docs/real_robot_handoff_20261104.md` — 真机交接与批次 A 设计
- `docs/camera_move_review.md` — 相机位移定量复核

数据与权重：见仓库根目录 `DATA.md`。
