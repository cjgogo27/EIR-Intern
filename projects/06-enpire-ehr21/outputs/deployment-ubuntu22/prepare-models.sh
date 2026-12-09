#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$project_root"
artifacts=outputs/deployment-ubuntu22/artifacts
mkdir -p "$artifacts"
.venv/bin/enpire piper prepare-model --station .local/stations/piper.yaml \
  --source .local/vendor/agx_arm_urdf --output "$artifacts/model-open" \
  --gripper-opening 0.1 --collision-method box_cells --cell-size 0.04
for opening in 0 0.1; do
  model=model-planning
  [[ "$opening" != 0.1 ]] || model=model-planning-open
  .venv/bin/enpire piper prepare-model --station .local/stations/piper.yaml \
    --source .local/vendor/agx_arm_urdf --output "$artifacts/$model" \
    --gripper-opening "$opening" --collision-method morphit --sphere-density 0.5 \
    --sphere-cache "$artifacts/sphere-cache" \
    --collision-srdf enpire/env/docs/deployment/ubuntu22/piper-collision-semantics.srdf
done
