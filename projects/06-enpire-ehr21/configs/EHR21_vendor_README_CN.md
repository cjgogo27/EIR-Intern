# EHR Half 便携运行包

本目录包含已编译的 `install/`、启动脚本 `run.sh`，以及项目所需第三方运行库
`third_party/`。目录可以放在用户主目录下的任意位置，不要求与打包机器路径一致。

## 系统前提

- Ubuntu 22.04 x86_64
- ROS 2 Humble Desktop
- 支持 OpenGL 的本地图形会话

若系统缺少 MuJoCo 查看器所需的图形库，可执行：

```bash
sudo apt install libglfw3 libglew2.2
```

项目的 MuJoCo、Pinocchio、Coal、OSQP、EigenPy、Torch 和 EtherCAT 运行库已经放在
本包的 `third_party/` 中。

## 启动

在解压后的 `ws_ehr_share` 目录内执行：

```bash
chmod +x run.sh
./run.sh -sg
```

日志默认写入本包的 `log/ctrl_log/`。停止程序：

```bash
./run.sh --stop
```

若要在终端直接查看最新日志：

```bash
tail -F log/ctrl_log/latest.log
```

## 注意

- 必须在本地桌面图形会话中运行；SSH 无图形转发时 MuJoCo 窗口无法显示。
- 遥控器未连接只会产生警告，不影响仿真启动。
- 如仍提示动态库缺失，请把 `log/ctrl_log/latest.log` 中第一处 `error while loading`
  发回排查，不要只发送 RViz 截图。
