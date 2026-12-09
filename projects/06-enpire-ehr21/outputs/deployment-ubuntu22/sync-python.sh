#!/usr/bin/env bash
# Reproduce the three runtime environments without altering the original lock.
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$project_root"
source ../.bootstrap/activate.sh
uv sync --locked --python 3.11 --extra cap --extra vision --extra vlm \
  --extra control-piper --extra camera-orbbec --extra experiment-ui --extra planning-local
[[ -x .local/sam3-venv/bin/python ]] || uv venv --python 3.11 .local/sam3-venv
uv --no-config pip install --python .local/sam3-venv/bin/python \
  --index-url https://download.pytorch.org/whl/cu128 \
  'torch==2.11.0+cu128' 'torchvision==0.26.0+cu128'
uv --no-config pip install --python .local/sam3-venv/bin/python \
  -c enpire/env/docs/deployment/ubuntu22/sam3-observed-constraints.txt \
  numpy pillow fastapi uvicorn pydantic requests opencv-python timm einops ftfy regex \
  iopath huggingface-hub pycocotools scipy tqdm typing-extensions setuptools hydra-core omegaconf psutil
[[ -x .local/qwen-venv/bin/python ]] || uv venv --python 3.11 .local/qwen-venv
uv --no-config pip install --python .local/qwen-venv/bin/python \
  -c enpire/env/docs/deployment/ubuntu22/qwen-observed-constraints.txt \
  -c outputs/deployment-ubuntu22/qwen-installed.txt \
  'vllm==0.11.2' 'torch==2.9.0' 'torchvision==0.24.0' 'transformers==4.57.6' 'numpy==2.2.6'
