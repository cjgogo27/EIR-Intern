#!/usr/bin/env bash
# FishROS alternative for installing Humble, followed by EHR21-specific packages.
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 22.04 && "$(uname -m)" == x86_64 ]]
if [[ ! -f /opt/ros/humble/setup.bash ]]; then
  cat <<'GUIDE'
鱼香 ROS 安装选项：
  1. 选择“一键安装 ROS”。
  2. 选择“高手模式”，以便明确选定版本。
  3. 当前 Ubuntu 系统源已可用，选择不更换系统源。
  4. ROS 镜像选择中科大或清华（均已验证可访问）。
  5. 选择 humble (ROS2)，然后选择桌面版。
安装结束后退出鱼香工具，本脚本会继续补齐 EHR21 依赖。
GUIDE
  mkdir -p "$script_dir/fishros-work"
  (
    cd "$script_dir/fishros-work"
    bash "$script_dir/packages/fishros-install.sh"
  )
fi
if [[ ! -f /opt/ros/humble/setup.bash ]]; then
  printf '%s\n' '尚未检测到 ROS 2 Humble；请保留鱼香安装器错误输出。' >&2
  exit 1
fi
sudo apt-get update
sudo apt-get install -y ros-humble-desktop ros-humble-ros2-control ros-humble-realtime-tools \
  libglfw3 libglew2.2 libyaml-cpp0.7 libboost-filesystem1.74.0 \
  libboost-serialization1.74.0 libjsoncpp25 liburdfdom-dev libconsole-bridge1.0 libstdc++6 \
  libassimp5 liboctomap1.9
printf '%s\n' 'ROS 2 Humble and EHR21 system dependencies installed. Simulation still needs verification.'
