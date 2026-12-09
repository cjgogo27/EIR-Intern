#!/usr/bin/env bash
# System Python + ROS only; starts an owned simulation, never the hardware backend.
set -eo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
workspace="$project_root/ENPIRE_ehr_21/ws_ehr_share"
export ROS_DOMAIN_ID="${EICAP_SIM_DOMAIN_ID:-87}"
export ROS_LOCALHOST_ONLY=1
unset PYTHONHOME PYTHONPATH VIRTUAL_ENV CONDA_PREFIX
export PATH="/usr/bin:/bin:$PATH"
source /opt/ros/humble/setup.bash
source "$workspace/install/setup.bash"
export EHR_THIRD_PARTY="$workspace/third_party"
# Same bundled runtime library locations as the vendor's run.sh.
for relative in eigenpy/install/lib eigenpy/build/lib coal/build/lib coal/install/lib openrobots/lib mujoco337/lib pinocchio/install/lib build/eiquadprog build/libode build/qpOASES/libs build/lib build osqp/build/out libtorch/lib ehr_deps/lib etherlab/lib; do
  library="$EHR_THIRD_PARTY/$relative"
  [[ -d "$library" ]] && export LD_LIBRARY_PATH="$library${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
done
exec /usr/bin/python3 "$project_root/tools/ehr21_state_bridge.py" \
  --workspace "$workspace" --output "$project_root/outputs/ehr21-adaptation/state.json" "$@"
