#!/usr/bin/env bash
# Standalone EHR21 gripper simulation only; never a physical-robot entry point.
set -e
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
if [[ ! -f /opt/ros/humble/setup.bash ]]; then
  printf '%s\n' 'ROS 2 Humble is missing. Run install-system.sh in a local terminal first.' >&2
  exit 1
fi
if [[ -n "${VIRTUAL_ENV:-}${CONDA_PREFIX:-}" ]]; then
  printf '%s\n' 'Open a clean terminal without a virtualenv or Conda environment.' >&2
  exit 1
fi
source /opt/ros/humble/setup.bash
cd "$project_root/ENPIRE_ehr_21/ws_ehr_share"
printf '%s\n' 'To stop all simulation processes later, run ./run.sh --stop in this directory.'
exec ./run.sh -sg
