#!/usr/bin/env bash
# Run the validated offline workbench and its two local vision services.
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$project_root"
source ../.bootstrap/activate.sh
.venv/bin/python - <<'PY'
import socket
for port in (6767,8402,18734):
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1',port))==0:
            raise SystemExit(f'Port {port} is in use. Stop the existing service before starting another copy.')
PY
runtime_logs="outputs/deployment-ubuntu22/runtime-$(date +%Y%m%dT%H%M%S)"
mkdir -p "$runtime_logs"
pids=()
cleanup() {
  trap - EXIT INT TERM
  for pid in "${pids[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
  for pid in "${pids[@]}"; do wait "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
wait_ready() {
  .venv/bin/python - "$1" "$2" "$3" <<'PY'
import json, os, sys, time, urllib.request
url, pid, name = sys.argv[1], int(sys.argv[2]), sys.argv[3]
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
deadline = time.monotonic() + 180
while time.monotonic() < deadline:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        raise SystemExit(f'{name} exited before becoming ready; inspect its runtime log.')
    try:
        with opener.open(url, timeout=3) as response:
            data = json.load(response)
        if name != 'SAM3' or data.get('model_loaded') is True:
            print(f'{name} ready.', flush=True)
            break
    except (OSError, ValueError):
        pass
    time.sleep(1)
else:
    raise SystemExit(f'{name} did not become ready in 180 seconds; inspect its runtime log.')
PY
}
bash outputs/deployment-ubuntu22/start-workbench.sh > "$runtime_logs/workbench.log" 2>&1 &
pids+=("$!")
wait_ready http://127.0.0.1:18734/api/mode "${pids[-1]}" EICaP
# Finish SAM3 allocation before vLLM measures free memory for its KV cache.
bash tools/start_sam3.sh > "$runtime_logs/sam3.log" 2>&1 &
pids+=("$!")
wait_ready http://127.0.0.1:6767/health "${pids[-1]}" SAM3
bash outputs/deployment-ubuntu22/start-qwen.sh > "$runtime_logs/qwen.log" 2>&1 &
pids+=("$!")
wait_ready http://127.0.0.1:8402/v1/models "${pids[-1]}" Qwen
printf 'Workbench ready: http://127.0.0.1:18734\nSelect simulation or physical robot in the browser.\nLogs: %s\nPress Ctrl+C here to stop these services.\n' "$runtime_logs"
wait -n "${pids[@]}"
