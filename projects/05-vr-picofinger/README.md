# 05 · VR PICOFinger（WebXR 手部追踪 → 灵巧手）

戴上 PICO / Quest，打开一个网页，抬手实时驱动灵巧手——**不需要 APK、Unity、ROS、厂商 SDK**。

上游仓库：[`cjgogo27/PICOFinger`](https://github.com/cjgogo27/PICOFinger)（本目录是同一份快照，去掉了 `.git`）。

## How it works

```
PICO / Quest 浏览器
  └─ WebXR XRHand：25 个手关节（3D，60–72 Hz）
       └─ WebSocket / HTTP POST
            └─ xr_server.py
                 ├─ 25 关节 → 每指屈曲度（关节角求和）
                 ├─ 自动标定 → 归一化 0..1
                 └─ 13 个目标位姿 → 串口 → DexH13
```

为什么用 WebXR：头显本来就带手部追踪，浏览器把关节暴露成 `XRHand`，没有 App 要编译/签名/安装；改一行、刷一下页面就行。关节是真 3D，不受透视和光照影响。

没有手部追踪时页面回退到**手柄扳机**（0..1 映射到所有手指），可以先验证链路。

## Quick start

```bash
pip install flask flask-sock pyserial
export DEXH13_PORT=/dev/ttyUSB0

# WebXR 必须安全上下文：HTTPS 或 localhost
mkdir -p certs
openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout certs/key.pem -out certs/cert.pem -days 3650 \
  -subj "/CN=<server-ip>"
export DEXH13_SSL_CERT=certs/cert.pem DEXH13_SSL_KEY=certs/key.pem
export DEXH13_WEB_PORT=8443
python3 xr_server.py
```

头显侧：

1. **PICO**：设置 → 交互 → **「手柄与手势自由切换」**（「仅手柄」时手部输入源不出现）。
2. **Quest**：设置 → 移动追踪 → 开 Hand tracking。
3. 同一局域网打开 `https://<server-ip>:8443/xr` → 接受自签名证书 → **Enter VR**。
4. 页面显示 `Hand: tracked`、`Inputs: N sources, M with hand data`、`Sending: XX Hz`。

## Endpoints

| 路径 | 用途 |
|---|---|
| `/xr` | 头显页面（WebXR + WebSocket） |
| `/ws/xr` | WebSocket 通道 |
| `/api/xr_frame` | 同一套数据的 HTTP POST（wss 被证书挡住时用） |
| `/api/status` | 链路状态、帧计数、最后错误（`hb_age/age/ev/err`） |
| `/api/start` / `/api/stop` | 使能 / 失能 |

关节顺序遵循 WebXR 规范：`wrist`、`thumb-metacarpal`、…、`pinky-finger-tip`，共 25 个。

## Pitfalls

- **按 Enter VR 后一直转圈**：必须 `new XRWebGLLayer(session, gl)` 设 `baseLayer`，每帧绑定 framebuffer、clear、flush；`requestAnimationFrame` 里的 `session` 必须是模块级变量。
- **没有手部数据**：交互模式是「仅手柄」；手在追踪体积外；某些系统只接受 `hand-tracking` 作为 **optional** feature，放进 `requiredFeatures` 会挂住。
- **WebSocket 连不上**：浏览器通常只对 `https://` 放行自签名证书，不管 `wss://`；页面自动回退 `POST /api/xr_frame`。彻底解决：`adb reverse tcp:8443 tcp:8443`，头显开 `http://localhost:8443/xr`。
- **动作抖**：先开合几次让自动标定学到范围；调 `Retargeter(alpha=)`；每帧限速在 `update()`（默认 400 单位/帧）。

## Adapting another hand

只改 `Hand` 类（`open/enable/disable/send/version`）和 `MOTOR_FINGER` 映射；不同 DoF 数量可以直接忽略多余关节。本实现实测：PICO 4 Ultra + DexH13（4 指 13 DoF，RS485 Modbus，右手 `0x79`）+ Ubuntu 22.04 / Python 3.10。

## Docs

`docs/VR-dual-piper-teleop-guide.md` 是同一时期做的双臂 Piper VR 遥操调研（questVR_ws / XRoboToolkit / Open-TeleVision 三条路线），可作为把本方案扩到机械臂的背景材料。
