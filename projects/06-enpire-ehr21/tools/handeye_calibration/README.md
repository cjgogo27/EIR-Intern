# 手眼标定：固定棋盘，wrist 辅助 top

提供独立 Tk 软件和实验工作台的一级「相机标定」分区，复用同一套采集、棋盘检测、Piper URDF 几何及求解算法。
全程棋盘固定在桌面；无需将棋盘安装到夹爪。先采集 wrist 多姿态，
求出 `T_link6_wrist` 与棋盘在基座中的 `T_base_board`；再用 top 观测同一棋盘：

```
T_base_board = T_base_link6 @ T_link6_wrist @ T_wrist_board
T_base_top = T_base_board @ inverse(T_top_board)
```

`T_A_B` 将 B 中的点变换到 A，列向量、平移米。世界系与 `base_link` 重合，
相机系为 RGB optical。TCP 不参与此求解，也不修改已保存 TCP。

## 网页标定

启动现有实验工作台（路径使用本机的配置和数据目录）：

```bash
.venv/bin/enpire piper web --station <station.yaml> \
  --artifacts <迁移资料目录> --output <工作台数据目录> \
  --port 18734 --allow-online
```

打开工作台的 `/#calibration`。「相机标定」与实验工作台、观测记录同级。
默认选择「重新标定 wrist，并更新 top」。页面初始化、新建会话均不连接设备。

1. 固定棋盘，确认模型与原点，勾选场景确认并点击「新建标定」。
2. 工作台保持离线模式，关闭其他相机工具，点击标定页「连接相机 / 只读反馈」。
   此处只接收 CAN 关节反馈，不发送运动或使能指令；与实验连接、独立相机预览互斥。
3. 每个腕部姿态停稳约 2 秒，冻结画面，点击实体标记旁的内角点端点。
   核对 O、X（9 点方向）、Y（6 点方向），勾选确认并保存。建议 20–30 组，最低 12 组。
4. 点击「③ 求解 wrist」。棋盘不动，断开后切换 top，保存 3–5 张同原点图像。
5. 点击「④ 求解 top 并导出」，检查残差。断开相机后，勾选应用确认并点击「应用到工作站」。
   仅更新工作站 `assets.extrinsics` 的路径和哈希；内参、RGB-D、TCP、桌面高度和其他配置保留。
   新实验与设备连接读取新外参；不自动发出机器人命令，也不自动认证绝对精度。

会话保存在工作台输出目录 `handeye-calibration/<会话 ID>/`，包含原图、关节位姿、
`session.json` 和求解后的 `extrinsics.json`。应用时另存 `station_before.yaml` 和 `activation.json`。
已应用的会话只读。页面支持恢复本网页生成的会话、回看原图、排除或恢复样本。

求解时若位置残差超过 10 mm 或角度残差超过 5°，页面会滚动到顶部报错，逐条列出超限样本的列表编号、位置残差和角度残差，并标记超限项。编号包含已排除样本，始终与右侧列表一致；wrist、复用 wrist 定位棋盘和 top 均支持。按编号回看并排除需要重采的样本，再补采、重新求解。超限提示来自本次联合求解，不会自动排除样本或更改标定结果。
改动 wrist 样本会使两相机结果失效，改动 top 样本只使 top 失效。
棋盘已移动时请新建会话。刷新页面不丢失服务器当前会话；服务器重启后从会话列表恢复。

「复用已有 wrist，仅更新 top」自动读取当前工作站外参并验证来源会话、模型和内参哈希。
须额外确认 wrist 安装等未改变，随后采集至少 3 组（建议 5 组）wrist 观测重新定位棋盘。
网页直接复用 `solve_wrist`、`locate_board_with_known_wrist` 和 `solve_top`。

## Tk 软件启动

```bash
.venv/bin/python -m tools.handeye_calibration.app \
  --station .local/stations/piper.yaml \
  --wrist-intrinsics <wrist/intrinsics.json> \
  --top-intrinsics <top/intrinsics.json> \
  --output <手眼数据根目录>
```

也可以从界面加载两份内参。启动时不会打开相机或 CAN。
默认从 `--station` 的 assets 读取两份内参和 URDF 并核对文件哈希；`--urdf` 可显式指定标准 Piper 模型。运动学使用项目现有 `PiperKinematics`，不再依赖缺失的 `real_deploy` 包。

相机采集与实验、内参工作台共用 `DabaiCamera` / Orbbec SDK。旧内参缺少 `capture_profile` 时界面会提示尚未核验 SDK 成像配置；正式重标定应使用当前 SDK 采集后求出的内参。新内参的成像配置会与当前帧匹配。
本工作台只适用于实机与所选模型一致的情况；仅凭 PIPER-L 文档名称不能证明模型一致。
关节零位或几何模型错误会直接传入手眼结果。不会用含未知工具偏移的 SDK 末端位姿代替 link6。

## 操作

1. 9×6 内角点、19.5 mm 格长，棋盘硬质平整，固定在桌面。
   在一个外侧**内角点**附近做标记并记下 X 沿 9 点长边、Y 沿 6 点短边。
   标记不要遮住角点；两台相机均观察棋盘同一面。每张图必须选同一个实体原点。
2. 加载两份内参，核对设备，确认模型与场景，选择 wrist，点击“连接 / 只读反馈”。
   使用内参中记录的同一物理 RGB 相机、同一分辨率和焦距；先关闭占用它的深度/内参工具。
3. 通过已有机械臂操作方式改变姿态。这里没有移动、使能或夹爪控制按钮。
   每次停稳至少 2 秒，完整看到棋盘，点击“停稳后冻结”。
4. 在冻结图中点击标记所对应的原点内角点，核对红色 O、X 和绿色 Y。
   普通棋盘的检测顺序可能相差 180°，程序允许选择首端或对角端反转整个序列。
   勾选“原点与方向一致、棋盘仍在原位”，再“保存这一组”。
5. 建议 20～30 个不同姿态，至少绕两个不同轴旋转，并改变距离和位置。
   最少 12 组；过于接近的关节姿态拒收。全程棋盘、基座不动。
6. 点击“求解 wrist”。通过后自动保存结果和逐组固定棋盘一致性残差。
   棋盘仍保持原位，断开 wrist，切换 top 并连接。
7. top 在相同棋盘摆放下保存 3～5 张，选择与 wrist 完全相同的原点和方向。
   点击“求解 top 并导出”。top 不需要改变机械臂姿态，不需要接收 CAN。
8. `session.json` 每组自动保存；`images/` 保存无标绘原图。
   每组 `capture_metadata` 记录设备、SDK 版本、RGB/深度流 profile、SDK 帧号/时间戳和主机发布时刻；原图不进行缩放或去畸变。
   `extrinsics.json` 包含两相机结果、变换方向、诊断、会话哈希。
   排除/恢复或增添样本后相应结果失效，旧导出归档为 `extrinsics_superseded_*`。
   使用恢复按钮或 `--session <session.json>` 继续同一采集组；若棋盘、基座或相机安装改变，必须新建。

## 仅更新 top：复用已有 wrist 外参，重新定位棋盘

适用于 top 相机位置改变、棋盘重新摆放，而 wrist 相机相对 link6 的安装、
成像设置、机器人模型和关节零位均未改变的情况。此流程不会重新估计
`T_link6_wrist`，也不会使用旧的 `T_base_board` 或 `T_base_top`。

1. 新开工作台，加载原 wrist 内参和当前 top 内参。不要恢复旧棋盘采集组。
2. 点击 **“仅更新 top：加载已有 wrist 外参…”**，选择原 `extrinsics.json`。
   它对应的 `session.json` 必须仍在导出文件记录的位置，哈希匹配。
   程序核对米单位、RGB optical/link6/base_link 坐标、变换方向、URDF 哈希
   和 wrist 内参哈希；加载不会连接相机或 CAN。
3. 勾选 wrist 安装等未改变的确认项。重新摆好并固定棋盘，标记实体原点；
   勾选场景确认。旧相机位置变化允许通过这个**新**采集组更新，原数据不覆盖。
4. 连接 wrist 和只读关节反馈。通过已有机械臂操作方式改变视角，停稳后冻结，
   每次选择同一实体原点并保存。至少 3 组，建议 5 组不同视角；重复姿态仍拒收。
   这里不需要完整手眼求解所需的 20～30 组，也不重新调用手眼优化器。
5. 点击 **“③ 定位新棋盘（保留 wrist 外参）”**。每组计算：

   ```text
   T_base_board[i] = T_base_link6[i] @ T_link6_wrist_old @ T_wrist_board[i]
   ```

   聚合新棋盘位姿并显示一致性残差。最大平移残差超过 10 mm 或旋转残差
   超过 5° 时拒绝求解；这些阈值只排查严重错误，不认证抓取精度。
6. 保持棋盘和基座原位，断开 wrist、切换并连接 top。拍 3～5 张，
   保持实体原点和轴向一致，点击 **“④ 求解 top 并导出”**。
7. 新 `extrinsics.json` 保留旧 wrist 变换，更新棋盘和 top 变换，格式继续兼容
   实验程序。来源引用和哈希随现有会话保存；旧结果不会覆盖。
   `independent_accuracy_verified=false`、`applied_to_robot=false`，必须独立验证后才恢复实验。

恢复新流程的会话时，需要重新确认安装及棋盘未移动。修改/排除 wrist 样本会使
新棋盘定位和 top 结果失效；修改 top 样本只使 top 结果失效。若采集两阶段之间
移动棋盘，或者 wrist 安装改变，请新建采集组；后者必须重新做完整手眼标定。

## 采集边界

- 求解仅使用 RGB + 棋盘几何。采集底层读取实验相同 RGB-D 流；深度不参与手眼求解。
- SocketCAN 只接收标准关节反馈 ID 0x2A5/6/7，每两个有符号大端 int32，单位 0.001°。
  不发送报文，不配置 CAN，不调用机器人 SDK，不改变真机代码。
- 六关节包到达间隔需 ≤30 ms；图像前约 1 秒、后 0.4 秒反馈连续且变化 ≤0.1°。
  若没有反馈或未停稳，会拒绝保存。时间是主机收帧时间，不是相机曝光同步。
  这只适用于静止采集，不能用作运动中同步测量；SDK/USB 缓冲延迟仍可能存在。图像与关节匹配使用 SDK 帧发布时刻，不使用角点检测结束时刻。
- PnP 重投影 >1.5 px 或固定性最大残差 >10 mm / 5° 会拦截求解。
  这些是发现严重问题的经验阈值，不能当作精度认证。平面 PnP 在接近正视时
  对姿态较敏感，wrist 需覆盖多种倾角。
- top 同一摆放的重复帧只反映重复性；错误的统一原点、棋盘在两个阶段之间移动、
  wrist/模型系统误差可能无法通过这些残差识别。由操作者确认原点与棋盘不动。
- 未做最终独立验证、抓取或写入控制器。结果明确 `independent_accuracy_verified=false`、
  `applied_to_robot=false`。

## 来源与测试

手眼与 PnP 直接调用 [OpenCV calib3d](https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html)。
CAN 格式核对 [官方 Piper SDK](https://github.com/agilexrobotics/piper_sdk/tree/c9e8a28174e71eeaac448593cb65f8ab258a92fe)，
master 提交 `c9e8a28174e71eeaac448593cb65f8ab258a92fe`，见 provenance 清单。
没有复制其控制实现；只实现接收三种公开反馈格式。

```bash
.venv/bin/python -m pytest -q -c /dev/null -p no:cacheprovider tools/handeye_calibration
```

测试为合成几何和假反馈，不访问硬件。包含变换方向、毫米/米单位、退化姿态、
棋盘移动、CAN 解码、过期/运动反馈、原图保存、恢复与结果失效。
