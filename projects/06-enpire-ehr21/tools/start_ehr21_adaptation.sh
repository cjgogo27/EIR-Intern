#!/usr/bin/env bash
# Compatibility shortcut: unified workbench plus the simulation-only backend.
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
exec bash "$project_root/tools/start_workbench.sh" --start-simulation
