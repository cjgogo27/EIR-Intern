#!/usr/bin/env bash
# Install documented Ubuntu 22.04 system and standalone EHR21 dependencies.
# Run this script in a local terminal; sudo prompts there, never in chat.
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
package_name=ros2-apt-source_1.3.0.jammy_all.deb
source_deb="$script_dir/packages/$package_name"
# Cached from the official release; digest matched GitHub's asset digest.
# Validate before asking for sudo, so a network failure cannot interrupt setup.
test -f "$source_deb"
printf '110b9a462d55252decb8b7c816f61c2ba0d9890ce5fb93ac504e97cae5860d76  %s\n' "$source_deb" | sha256sum -c -
. /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 22.04 && "$(uname -m)" == x86_64 ]]
printf '%s\n' '[1/3] Installing base Ubuntu dependencies (already installed packages are kept).'
sudo apt-get update
sudo apt-get install -y build-essential cmake pkg-config git git-lfs curl ca-certificates \
  ffmpeg tmux unzip rsync bubblewrap libgl1 libegl1 libglib2.0-0 libglfw3 \
  libglew2.2 libusb-1.0-0 libudev1 libgomp1 mesa-utils can-utils software-properties-common
sudo add-apt-repository -y universe
printf '%s\n' '[2/3] Installing the verified local ROS apt source package.'
sudo dpkg -i "$source_deb"
printf '%s\n' '[3/3] Installing ROS 2 Humble and EHR21 native dependencies.'
sudo apt-get update
sudo apt-get install -y ros-humble-desktop ros-humble-ros2-control ros-humble-realtime-tools \
  libglfw3 libglew2.2 libyaml-cpp0.7 libboost-filesystem1.74.0 \
  libboost-serialization1.74.0 libjsoncpp25 liburdfdom-dev libconsole-bridge1.0 libstdc++6 \
  libassimp5 liboctomap1.9
printf '%s\n' 'System and ROS 2 Humble packages installed.'
