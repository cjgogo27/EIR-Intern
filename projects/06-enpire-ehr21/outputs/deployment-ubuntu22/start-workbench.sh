#!/usr/bin/env bash
# Unified selector; startup itself does not connect devices or authorize motion.
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$project_root"
source ../.bootstrap/activate.sh
exec bash tools/start_workbench.sh
