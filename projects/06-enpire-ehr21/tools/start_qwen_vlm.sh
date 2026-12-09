#!/usr/bin/env bash
# Thin launcher for the upstream vLLM server used by ENPIRE's Qwen transport.
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
qwen_runtime="${QWEN_RUNTIME:-$project_root/.local/qwen-venv}"
qwen_model="${QWEN_MODEL_PATH:-$project_root/.local/models/Qwen3-VL-8B-Instruct-FP8}"
exec "$qwen_runtime/bin/vllm" serve "$qwen_model" \
  --served-model-name "${QWEN_SERVED_MODEL:-Qwen3-VL-8B-Instruct-FP8}" \
  --host "${QWEN_HOST:-127.0.0.1}" --port "${QWEN_PORT:-8402}" \
  --gpu-memory-utilization "${QWEN_GPU_MEMORY_UTILIZATION:-0.45}" \
  --max-model-len 6144 --max-num-seqs 1 --enforce-eager \
  --limit-mm-per-prompt '{"image":2,"video":0}' \
  --mm-processor-kwargs '{"max_pixels":1048576}'
