#!/usr/bin/env bash
# Isolated SAM3 runtime; existing HTTP segmentation API is preserved.
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
sam3_runtime="${SAM3_RUNTIME:-$project_root/.local/sam3-venv}"
sam3_source="${SAM3_SOURCE:-$project_root/.local/vendor/sam3}"
sam3_checkpoint="${SAM3_CHECKPOINT:-$project_root/.local/models/sam3/sam3.pt}"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
export PYTHONPATH="$project_root:$sam3_source"
cd "$project_root"
exec "$sam3_runtime/bin/python" -m enpire.env.forge.tools.vision.serve_sam3 \
  --host "${SAM3_HOST:-127.0.0.1}" --port "${SAM3_PORT:-6767}" \
  --native-checkpoint "$sam3_checkpoint" --preload "$@"
