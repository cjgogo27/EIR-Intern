# 04 · PaXini DexH13 灵巧手

一只国产灵巧手的完整可用栈：**驱动 + 猜拳/模仿 + Web 控制台 + VR 遥操 + 数据录制 + 力控抓握 + 1,140 点触觉**。

上游仓库：[`cjgogo27/DexFingerGuessing`](https://github.com/cjgogo27/DexFingerGuessing)（本目录是同一份快照，去掉了 `.git` 与 `.venv`）。

## Hardware

| 项 | 值 |
|---|---|
| 手 | PaXini **DexH13**，右手，从站 `0x79`（左手 `0x78`） |
| 自由度 | 13 电机 / 4 指（拇指+食指+中指+无名指，**无小指**） |
| 链路 | RS485 / Modbus RTU，8N1 |
| 波特率 | 固件 1.x **460800**；2.x **4,000,000** |
| USB-RS485 | 必须 **PL2303GR**（CH340 最高 3 Mbaud，不行） |
| 供电 | 24–48 V DC，3 A |

## Features

| 能力 | 入口 |
|---|---|
| 驱动层（自研 Modbus + 官方 SDK 双后端，自动探测波特率） | `dexh13/` |
| 猜拳 | `games/rps.py` + Web RPS 模式（摄像头 21 点手骨架识别石头/剪刀/布） |
| 模仿 | `games/mimic.py` + Mimic 模式 |
| Web 控制台（MJPEG + 骨架 + Preview/Mimic/RPS/VR + 回零） | `web/app.py` |
| VR 遥操（WebXR 25 关节 → 13 DoF） | `/xr`（见 05 项目） |
| 数据录制（30 Hz 指令+实测+电流） | 控制台「开始录制」→ `records/<ts>/trace.csv` |
| 力控抓握（电流 + 位置停滞双判据，逐指冻结） | 控制台「力控抓握」 |
| 触觉 Studio（1,140 点 × 3 轴 → MJPEG，可录 npz） | `tools/tactile_studio.py` |
| 六节课程（扫描 → 读寄存器 → 使能 → 录数据） | `lessons/l1..l6` |

## Quick start

```bash
pip install -r requirements.txt
bash scripts/fetch_model.sh        # 7.8 MB 手部关键点模型
python3 scripts/check_env.py       # 依赖/模型/串口/相机逐项打勾
python3 web/app.py                 # http://<host>:8000
```

VR 需要 HTTPS：

```bash
export DEXH13_SSL_CERT=certs/cert.pem DEXH13_SSL_KEY=certs/key.pem
export DEXH13_WEB_PORT=8443
python3 web/app.py
```

## Protocol notes

寄存器映射与抓包在 `docs/PROTOCOL.md`。三个坑：

1. 位置/电流是 **signed int16**，按无符号读会把 −17 读成 65519。
2. `0x2010` / `0x2020` 只写，读回永远 `0xFFFF`。
3. 使能要五步序列，少一步关节不动。

固件 1.4.4 只把「11 个模组合力 + 温度」搬上 Modbus；1140 点阵列必须 2.0.2。升级后 `getAllTactileData()` 返回 11 传感器 / 1,140 点 × 3 轴 / 11 温度，~15 ms、~65 Hz。升级过程与踩坑见 `docs/DexH13触觉问题_诊断与解决方案_20261107.md`、`docs/DexH13_解决方案_执行版_20261107.md`。

## Limits

- 四指（无小指）；`joint1`（外展）不接受非零值，被固定在 0，电机映射到 `joint2..4`。
- 单目相机，无深度/无标定；移动相机要重标。
- 单串口所有者：控制台、触觉 Studio、CLI 脚本不能同时开。
- 1.x 固件没有力控（在 2.0 SDK）。

## Layout

```
dexh13/       crc / protocol / transport / hand / sdk_hand / grasp / retarget
games/        rps.py · mimic.py
web/          app.py + templates/index.html
tools/        tactile_studio.py
lessons/      l1_probe → l6_record
docs/         PROTOCOL.md · HARDWARE.md · DATA.md + 两篇触觉攻坚文档
scripts/      fetch_model.sh · check_env.py · recover_camera.sh
```
