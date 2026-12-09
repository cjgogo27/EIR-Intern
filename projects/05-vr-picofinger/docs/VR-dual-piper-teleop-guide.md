# VR 双臂 Piper 遥操作：落地方案 + 联网教程索引

> 适用硬件：AgileX（松灵）PiPER 机械臂 ×2 + Meta Quest 2/3 或 PICO 4。
> 说明：官方仓库源码（questVR_ws 的双臂遥操脚本、launch、URDF/IK 参数）已实际抓取核对，非二手转述。

---

## 0. 先看结论：三条路线怎么选

| 路线 | 控制方式 | 硬件成本 | 代表仓库 | 适合场景 |
|---|---|---|---|---|
| **A. VR 手柄位姿映射**（推荐入门） | Quest 手柄 6DoF 位姿 → 增量坐标 → IK 求关节角 | 只需一台 Quest（已有）| [agilexrobotics/questVR_ws](https://github.com/agilexrobotics/questVR_ws) | 快速上手、采模仿学习数据、任务空间直觉操作 |
| **B. 主从臂关节复制** | 主臂关节角直通从臂（1:1 复制） | 需再买 2 条主臂（Piper 主臂 / U-Arm / Alicia-DL）| [ZhiruiLv/Piper-Dual-Teleop](https://github.com/ZhiruiLv/Piper-Dual-Teleop)、[innovator-zero/piper-aio](https://github.com/innovator-zero/piper-aio)、`piper_sdk` 主从模式 | 数据质量要求高、精细接触任务（ALOHA 系） |
| **C. 通用 XR 遥操框架** | XR 头显 + PC Service + Python SDK，自己接 Piper | 需 PICO/Quest + 自己写映射 | [XR-Robotics/XRoboToolkit](https://github.com/XR-Robotics/XRoboToolkit-Unity-Client)、[OpenTeleVision/TeleVision](https://github.com/OpenTeleVision/TeleVision) | 需要主动视觉/立体回传、做研究发论文 |

**一句话建议**：目标是"双臂 Piper + VR 尽快跑起来并采数据"→ 直接走 **路线 A（questVR_ws）**；如果实验室已有主臂（Cobot Magic 一类的 4 臂配置）→ 走 **路线 B**；要做"机器人第一视角立体回传 + 主动视觉"研究 → 在 A 的基础上加 **路线 C** 的 XRoboToolkit 视频通道。

---

## 1. 路线 A：官方 `questVR_ws` 完整部署教程

仓库：[agilexrobotics/questVR_ws](https://github.com/agilexrobotics/questVR_ws)（官方，ROS1 Noetic + Python 3.9 + CasADi/Pinocchio IK）
底层依赖：[agilexrobotics/Piper_ros](https://github.com/agilexrobotics/Piper_ros)、[rail-berkeley/oculus_reader](https://github.com/rail-berkeley/oculus_reader)

### 1.1 系统架构（双臂实际数据流）

```
Meta Quest 2/3 (teleop-debug.apk)  --USB / adb tcpip 5555-->
   oculus_reader.get_transformations_and_buttons()      # 手柄 TF + 按键
        |
        v
   pub_pose.py  (100Hz)                                  # 坐标轴校正 adjustment_matrix
        --> /right_handle_pose , /left_handle_pose (PoseStamped) + TF: vr_device -> *_controller
        |
        v
   teleop_double_piper.py
        calc_pose_incre():  增量位姿 = T(零点偏置) · inv(T_按下A/X时刻) · T_当前手柄
        Arm_IK (CasADi + Pinocchio, 锁 joint7/joint8, 加 "ee" frame)
        --> IK 解算 6 关节角 + 自碰撞检测 pin.computeCollisions
        |
        v
   piper_control.py 发布 /left_joint_states , /right_joint_states  (joint1..6 + 夹爪)
        |
        v
   piper_ros 驱动 --> CAN --> 左/右 PiPER 机械臂
```

### 1.2 依赖安装（官方 README 原文）

```bash
sudo apt install android-tools-adb

conda create -n vt python=3.9
conda activate vt
conda install pinocchio==3.2.0 casadi==3.6.7 -c conda-forge
pip install meshcat rospkg pyyaml pure-python-adb piper-sdk
```

### 1.3 Quest 侧准备（最容易卡住的一步）

1. **开启开发者模式**（不开无法装第三方 APK）：
   - 已有：`设置 → 高级 → 开发者 → 启用开发者设置`
   - 没有：注册 Meta 开发者账号 → 创建组织（绑卡验证）→ 手机 Meta Quest App → 设备设置 → 开发者模式 → 开
   - 头显内：`设置 → 系统 → 开发者选项 → 打开"未知来源"`
2. **屏幕常亮改成 4 小时**：`设置 → 常规 → 电源 → 显示屏关闭时间 → 4 小时`（否则息屏后 TF 乱飘，机械臂会乱飞）
3. **安装 APK**（`questVR_ws/src/oculus_reader/APK/teleop-debug.apk`）：
   - 无网络（推荐）：数据线连 PC → 头显点"允许 USB 调试" → `adb install 路径/teleop-debug.apk`
   - 有稳定代理：头显里装 Mobile VR Station，把 APK 放 Download 目录后侧载
4. **USB 连接流程**：USB3.0 线连 PC → 头显点左下角铃铛"检测到 USB" → 扳机点通知 → "允许 USB 调试？"→ 允许。
   - Quest 每次重启后这一步必须重做。

### 1.4 编译与 URDF 路径修正

```bash
git clone git@github.com:agilexrobotics/questVR_ws.git
cd questVR_ws
catkin_make          # 官方测试环境 Ubuntu 20.04
```

**必改**：`src/piper_description/urdf/piper_description.urdf` 里所有 STL 的绝对路径用户名，例如把
`/home/agilex/questVR_ws/src/.../base_link.STL` 改成 `/home/<你的用户名>/questVR_ws/src/.../base_link.STL`。
（Pinocchio 靠这个 URDF + meshes 建模型，路径错会直接崩。）

### 1.5 双臂 CAN 配置（双臂的坑点，务必按顺序）

```bash
cd ~/questVR_ws/src/Piper_ros

# 只插左臂 CAN 线
bash find_all_can_port.sh     # 记录左臂端口号
# 再插右臂 CAN 线
bash find_all_can_port.sh     # 记录右臂端口号
```

把两个端口号写进 `can_config.sh` 的 `USB_PORTS`（约 111/112 行）：

```bash
if [ "$EXPECTED_CAN_COUNT" -ne 1 ]; then
    declare -A USB_PORTS
    USB_PORTS["1-8.1:1.0"]="left_piper:1000000"   # 左机械臂
    USB_PORTS["1-8.2:1.0"]="right_piper:1000000"  # 右机械臂
fi
```

```bash
bash can_config.sh            # 重命名并拉起两个 CAN 口
```

> 目的：让"哪个 USB 口 = 哪条臂"稳定下来。否则重启后会左右互换，**遥操时两臂会互相打架**。

### 1.6 启动遥操

```bash
source ~/questVR_ws/devel/setup.bash
conda activate vt

roslaunch oculus_reader teleop_single_piper.launch    # 单臂
roslaunch oculus_reader teleop_double_piper.launch    # 双臂（建议先用单臂调通）
```

`teleop_double_piper.launch` 内容（可自行核对）：

```xml
<launch>
  <include file="$(find piper)/launch/start_double_piper.launch"/>
  <node name="teleop_double_piper_node" pkg="oculus_reader" type="teleop_double_piper.py" output="screen" />
  <node name="pub_pose_node"          pkg="oculus_reader" type="pub_pose.py"          output="screen" />
  <node name="rviz" pkg="rviz" type="rviz" args="-d $(find oculus_reader)/config/oculus_reader.rviz" />
</launch>
```

报错 `Device not found. Make sure that device is running and is connected over USB` = 头显调试模式没开/没授权，按 1.3 第 4 步重连，然后**关掉程序重跑**。

### 1.7 手柄按键映射（双臂源码实测语义）

| 手柄 | 作用 | 代码位置 |
|---|---|---|
| **A**（右手柄） | 右臂回到初始点位，并把**当前右手柄位姿记为右臂工作原点** `base_RR` | `teleop_double_piper.py` → `right_handle_pose_callback` |
| **B**（右手柄） | **按住**才向机械臂发指令，松开立即停（安全开关） | 同上，`b = buttons['B']` |
| **X**（左手柄） | 左臂回零 + 记左臂工作原点 `base_LL` | `left_handle_pose_callback` |
| **Y**（左手柄） | 按住才控制左臂，松开停 | 同上 |
| **右扳机 rightTrig** | 右臂夹爪开度 = `value * 0.07`（0–0.07 m） | `r_gripper_value` |
| **左扳机 leftTrig** | 左臂夹爪开度 | 同上 |
| 摇杆 / 握持键 | 本仓库双臂脚本未使用（单臂脚本另有用法可参考） | — |

**上机顺序（官方再三强调）**：
1. 确认 VR 屏幕常亮、RViz 里 `left_controller` / `right_controller` 坐标**静止不飘**；
2. 先按 **A**（右）/ **X**（左）回零并锁定原点；
3. 再按住 **B** / **Y** 开始遥操；
4. 收工时先把机械臂移回初始位置附近，再按 A/X 复位。

### 1.8 关键参数与"防飞车"保护（改代码时必看）

| 参数 | 值 | 含义 |
|---|---|---|
| `zero_matrix` / `base_RR` `base_LL` | `[0.19, 0.0, 0.2]` | 手柄零点到机械臂初始末端位姿的平移偏置；换安装位置必须重标 |
| 增量位姿公式 | `T_zero · inv(T_base) · T_now` | **相对增量控制**：按 A/X 那瞬间即"原点"，手柄动多少机械臂动多少 |
| IK 权重 | `pos 1.0 / ori 0.1`，`minimize 20*cost + 0.01*reg` | 位置优先、姿态放开，避免双腕抖动 |
| 关节限位 | `opti.bounded(lowerPositionLimit, upperPositionLimit)` | 硬约束，超限无解 |
| 突变保护 | `max_diff > 30/180*π` 时重置初值 | IK 跳变熔断，防关节大幅跳动 |
| 自碰撞 | `pin.computeCollisions` 每帧检测 | 碰撞时终端红字告警（**只告警、不停机**）|
| 控制频率 | `pub_pose.py` 100 Hz | 实际跟随受 CAN + IK 求解耗时限制 |

已知短板（接手后建议补）：
- 自碰撞检测只打印不停机；
- IK 求解失败返回 `None` 时静默跳过该帧（表现为"卡住不动"）；
- CAN 名/端口硬编码，换机器必须改；
- 没有专门的急停按键，靠"松开 B/Y" + 物理断电。

### 1.9 无线模式（可选）

```bash
adb tcpip 5555                       # USB 连着时执行
adb connect <Quest_IP>:5555          # IP 在头显 Wi-Fi 详情里看
# 代码里：OculusReader(ip_address='192.168.1.101')
```
务必用 **5GHz** Wi-Fi；Quest 彻底关机重启后要重新 `adb tcpip`。

---

## 2. 路线 B：主从臂（不用 VR，但数据质量最高）

### 2.1 Piper 原生主从模式（2 条 Piper 互为主从，成本最低）

官方文档：[piper_sdk/asserts/double_piper.MD](https://github.com/agilexrobotics/piper_sdk/blob/master/asserts/double_piper.MD)

```python
from piper_sdk import *
# 主臂
C_PiperInterface(can_name='can0', judge_flag=True).MasterSlaveConfig(0xFA, 0, 0, 0)
# 从臂
C_PiperInterface(can_name='can0', judge_flag=True).MasterSlaveConfig(0xFC, 0, 0, 0)
```

要点：
- 两条臂的 CAN 接到**同一个 CAN 模块**上；
- **先给从臂上电，再给主臂上电**，等几秒即可遥操；
- 从臂若要脱离主臂单独用 SDK 控制，**必须先拔掉主臂的航空插头**（主臂一直在发 0x155/0x156/0x157/0x159/0x151 控制帧，否则从臂失控）；
- 从臂高跟随模式：`MotionCtrl_2(0x01, 0x01, 100, 0xAD)`（速度比在该模式下失效）。

### 2.2 U-Arm 主臂双臂方案（社区，含数据采集）

仓库：[ZhiruiLv/Piper-Dual-Teleop](https://github.com/ZhiruiLv/Piper-Dual-Teleop)

```bash
conda create -n piper_teleop python=3.10 -y
conda activate piper_teleop
pip install -r requirements.txt     # numpy pyserial python-can [+ h5py opencv pyrealsense2]

cd piper_sdk/piper_sdk && bash can_muti_activate.sh   # 稳定 can_left / can_right
# ARM_CONFIGS: U-Arm /dev/ttyUSB0 -> can_right, /dev/ttyUSB1 -> can_left
python piper_teleop/piper_teleop_dual.py                    # 先设 DRY_RUN=True 空跑验证映射
python piper_teleop/data_collect/teleop_with_recording.py   # Enter/Space 开始/停止，y 保存
python view_episode_sync.py ./data/episode0.hdf5 --all      # 同步性检查
python check_data_quality.py ./data --plot --output ./quality_report
```
主臂为 [LeRobot-Anything-U-Arm](https://github.com/MINT-SJTU/LeRobot-Anything-U-Arm) Config1（7 通道舵机：0–5 关节、6 夹爪）。
输出 HDF5：`observation/qpos [T,14]`、`joint_action/vector [T,14]`、左右 endpose、图像组。

### 2.3 四臂 + LeRobot + 策略推理全流程

仓库：[innovator-zero/piper-aio](https://github.com/innovator-zero/piper-aio)（Piper / Cobot Magic 模仿学习全栈）

- 硬件：**4 条 Piper（2 主 2 从）+ 2 个 USB-CAN + 3 路 RealSense**（前视 + 双腕）
- `./start_mode0.sh` 采数据 / `./start_mode1.sh` 从臂执行（回放、推理）
- 流程：`collect_data.py` → `visualize_episodes.py` → `replay_data.py` → `convert_to_lerobot.py` → `infer_sync.py` / `infer_async.py`（openpi，支持 RTC 异步推理）
- 适合"采数据 → 训策略 → 上机"完整闭环

### 2.4 其他主臂选项

- Synria **Alicia-DL 示教臂 → PiPER**：官方文档 [docs.sparklingrobo.com](https://docs.sparklingrobo.com/docs/alicia-d-series/leader/doc_04_teleop-piper)（含调零对齐、`alicia_tele_piper.py`），另有"双臂遥操作 (Dual-Arm Teleop)"专栏。
- 松灵 U-Arm（自家主臂，见 2.2）。

---

## 3. 路线 C：通用 XR 遥操框架（想要第一视角 / 立体回传）

### 3.1 XRoboToolkit（PICO / Quest）

- Unity 客户端：[XRoboToolkit-Unity-Client](https://github.com/XR-Robotics/XRoboToolkit-Unity-Client)
- PC 服务：[XRoboToolkit-PC-Service](https://github.com/XR-Robotics/XRoboToolkit-PC-Service) + Python 绑定 [Pybind](https://github.com/XR-Robotics/XRoboToolkit-PC-Service-Pybind)
- 论文：XRoboToolkit: A Cross-Platform Framework for Robot Teleoperation（arXiv:2508.00097）
- NVIDIA 把它作为 GR00T 全身遥操前端：[VR Teleop Setup (PICO)](https://nvlabs.github.io/GR00T-WholeBodyControl/getting_started/vr_teleop_setup.html)

Python 侧 API（接 Piper 只需再写一层映射）：

```python
import xrobotoolkit_sdk as xrt
xrt.init()
left_pose  = xrt.get_left_controller_pose()     # 7 维 x,y,z,qx,qy,qz,qw
right_pose = xrt.get_right_controller_pose()
left_trig  = xrt.get_left_trigger();  right_trig = xrt.get_right_trigger()
a = xrt.get_A_button();  x = xrt.get_X_button()
xrt.get_left_hand_tracking_state()              # 手指关节（可接灵巧手）
xrt.get_body_joints_pose()                      # 全身 24 关节（需 motion tracker）
xrt.close()
```

性能（官方 README）：姿态通道 **90 Hz / 56 B 每帧**；视频链路 ~100 ms 延迟（720P×2@60FPS）；支持 ZED 立体视频回传与"机器人视角 → 操作者"3D 显示。**做双臂 Piper 就是把 `get_*_controller_pose()` 喂给第 1.7 节那套增量 + IK 逻辑**，比 questVR_ws 的 adb/USB 方案更工程化。

### 3.2 Open-TeleVision（WebXR，学术标配）

仓库：[OpenTeleVision/TeleVision](https://github.com/OpenTeleVision/TeleVision)（CoRL 2024，UCSD/MIT）
- Quest 本地串流要点见该仓库 [issue #12](https://github.com/OpenTeleVision/TeleVision/issues/12)；Vision Pro 需 mkcert 自签证书 + Safari 开 WebXR flag；Quest3 建议 `ngrok` 做 https 隧道
- 中文复现教程（环境、ZED SDK、证书、ACT 训练全流程）：[OpenTeleVision 复现及机器人迁移（阿里云开发者社区）](https://developer.aliyun.com/article/1592539)
- 特点：主动视觉（颈部 2–3 DoF 跟随头部）+ 立体第一视角 + ACT，60 Hz 闭环

### 3.3 竞赛级参考（双臂 + VR + LfD）

ICRA 2025 WBCD 冠军方案：[Taming VR Teleoperation and Learning from Demonstration for Multi-Task Bimanual Table Service Manipulation](https://arxiv.org/abs/2508.14542)（arXiv:2508.14542）—— 大部分子任务用高保真 VR 遥操，pizza 放置用 100 条遥操演示训 ACT。"哪些用遥操、哪些用策略"的决策范式值得直接借鉴。

---

## 4. 双臂特有工程 checklist（踩坑清单）

1. **左右 CAN 命名稳定化**：`ethtool -i canX` 查 bus-info 写进 `USB_PORTS`，否则重启后左右互换 → 两臂互撞。
2. **坐标系对齐**：questVR_ws 用 `adjustment_matrix()`（`adj_mat @ T @ r_adj`，`r_adj = (-π, 0, -π/2)`）把 Quest 坐标系转到机器人坐标系；双臂各自有 `base_LL/base_RR`，**左右手柄必须分别按 X/A 重新锁定原点**。
3. **工作空间缩放与软限位**：Piper 臂展 ~600 mm，人手范围更大。社区 xArm→Piper 适配建议 `scaleFactor ≈ 0.75`、`positionOffset (0,0,0.3)`、`rotationOffset (0,90,0)`，软限位 `X/Y ∈ ±400 mm、Z ∈ [50,700] mm`（参考 [Robotics Center Quest3 指南](https://www.roboticscenter.ai/hardware/quest3/setup)）。
4. **限速**：起点 `SPEED_PERCENT = 20~25`，方向映射确认无误后再提速。
5. **安全分层**：① 按住才动（B/Y 松手即停）② 关节限位 ③ IK 跳变熔断 ④ 自碰撞检测 ⑤ 物理急停/断电必须在手边。
6. **头显常亮**：息屏 = TF 漂移 = 机械臂乱飞，可物理遮挡传感器。
7. **频率与延迟**：pose 100 Hz → IK（IPOPT, max_iter=50）→ 关节指令；IK 跟不上就降频、放宽 tol 或换解析 IK。
8. **数据落盘**：HDF5 `[T,14]`（左 7 + 右 7）+ 3 路相机（前视 + 双腕）→ LeRobot v2.1 / RLDS → ACT / openpi；同步推理用 `chunk_size`，异步用 RTC（`--mode rtc --delay --exec_horizon`）。
9. **USB 带宽**：3 路 RealSense + 2 个 CAN 很吃带宽，会出现 `syn fail` 丢帧，注意分控 USB 控制器。

---

## 5. 教程 / 资源索引

### 官方（松灵 AgileX）
| 资源 | 链接 | 内容 |
|---|---|---|
| questVR_ws | https://github.com/agilexrobotics/questVR_ws | **双臂 VR 遥操主仓库**，中文 README + 无线模式 |
| Piper_ros | https://github.com/agilexrobotics/Piper_ros | ROS1 驱动、`can_config.sh`、单/双臂 launch |
| piper_sdk | https://github.com/agilexrobotics/piper_sdk | Python SDK；`asserts/double_piper.MD` 主从双臂 |
| Agilex-College | https://github.com/agilexrobotics/Agilex-College | 松灵学院示例集（手柄/手机/手势遥操、手眼标定、MoveIt、Isaac Sim/Lab） |
| CSDN 专栏「玩转PiPER」（23 期） | https://blog.csdn.net/2508_90533928/category_13023059.html | 官方技术生态中心连载：手柄遥操、MoveIt、Isaac Sim、Genesis 等 |
| CSDN 第十弹：手柄遥操机械臂 | https://blog.csdn.net/2508_90533928/article/details/153253949 | 手柄按键映射 + 三种 IK 后端（pinocchio / PyRoKi / cuRobo）选型 |

### 社区 / 论文 / 视频
| 资源 | 链接 | 备注 |
|---|---|---|
| Piper-Dual-Teleop | https://github.com/ZhiruiLv/Piper-Dual-Teleop | U-Arm 双臂遥操 + HDF5 采集 + 数据质检/后处理 |
| piper-aio | https://github.com/innovator-zero/piper-aio | 4 臂全流程 + LeRobot 转换 + openpi 同步/异步推理 |
| lerobot_robot_piper | https://github.com/AgRoboticsResearch/lerobot_robot_piper | LeRobot 的 Piper 适配 |
| XRoboToolkit | https://github.com/XR-Robotics/XRoboToolkit-Unity-Client | PICO/Quest → PC 姿态 + 立体视频框架 |
| Open-TeleVision | https://github.com/OpenTeleVision/TeleVision | WebXR 遥操 + 主动视觉 + ACT |
| Open-TeleVision 中文复现 | https://developer.aliyun.com/article/1592539 | 环境/ZED/证书/训练逐步说明 |
| WBCD 冠军技术报告 | https://arxiv.org/abs/2508.14542 | 双臂 VR 遥操 + LfD 实战 |
| GR00T VR Teleop (PICO) | https://nvlabs.github.io/GR00T-WholeBodyControl/getting_started/vr_teleop_setup.html | XRoboToolkit 装配/校准完整流程 |
| Quest3 VR Teleop 通用指南 | https://www.roboticscenter.ai/hardware/quest3/setup | UDP 架构、scale/offset 标定、安全清单（英文） |
| AgileX Piper 部署指南 | https://www.roboticscenter.ai/hardware/agilex-piper/setup | CAN / piper_sdk / ROS2 / VR 全链路（英文） |
| 松灵 Cobot Magic ALOHA-ACT 演示 | https://www.bilibili.com/video/BV1ZM4m1r73B/ | 双臂协同采集→推理全流程视频 |
| Alicia-DL 示教臂遥操 PiPER | https://docs.sparklingrobo.com/docs/alicia-d-series/leader/doc_04_teleop-piper | 非 VR 路线，含调零与双臂专栏 |

---

## 6. 建议实施顺序（可直接当周计划）

1. **D1–D2｜CAN + 单臂打通**：装 `piper_sdk`，`find_all_can_port.sh` / `can_config.sh`；用 SDK demo 使能、读关节、发一次 `JointCtrl`；确认左右 CAN 命名稳定。
2. **D3–D4｜Quest 侧打通**：开发者模式 + APK + `adb devices` 能看到设备；跑 `pub_pose.py`，在 RViz 里确认 `left_controller` / `right_controller` 坐标稳定不飘。
3. **D5–D6｜单臂 VR 遥操**：跑 `teleop_single_piper.launch`，低速验证"手柄动 ↔ 机械臂动"方向一致（不一致先改 `adjustment_matrix` / URDF 坐标约定，别急着提速）。
4. **D7–D8｜双臂合璧**：`teleop_double_piper.launch`，左右分别按 X / A 锁原点；先"两手同时缓慢画圆/平移"，再试双爪协同抓放。
5. **D9–D10｜安全加固**：自碰撞改成"停机"而非"打印"；加手柄急停键 + 键盘软急停；IK 失败保持上一帧。
6. **W3｜数据采集**：接 3 路相机，按 `Piper-Dual-Teleop` 的 HDF5 结构或 `piper-aio` 的 `collect_data.py` 落盘，用 `check_data_quality.py` 质检。
7. **W4｜转格式训策略**：HDF5 → LeRobot v2.1 → ACT / openpi；先 sync 推理跑通，再上 RTC 异步提升成功率。

> 环境备注：当前这台机器的 `git` 走本地代理 `127.0.0.1:7897`，该代理当前不可用，所以**直连 GitHub 会失败**。要在这台机器上克隆上述仓库，需要先恢复代理或改用镜像源（本文内容即通过镜像抓取核对）。