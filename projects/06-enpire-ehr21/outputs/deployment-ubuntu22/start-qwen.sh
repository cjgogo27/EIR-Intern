#!/usr/bin/env bash
# 0.45 left only 0.47 GiB KV cache on this host; 6144 tokens require 0.84 GiB.
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$project_root"
export QWEN_GPU_MEMORY_UTILIZATION="${QWEN_GPU_MEMORY_UTILIZATION:-0.50}"
exec bash tools/start_qwen_vlm.sh
