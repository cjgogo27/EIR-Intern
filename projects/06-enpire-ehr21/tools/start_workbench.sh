#!/usr/bin/env bash
# Unified selector. Default startup does not connect hardware or start simulation.
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
source ../.bootstrap/activate.sh
.venv/bin/python - <<'PY'
import socket
from enpire.env.forge.ehr21.workbench import inspect_profile
inspect_profile('ENPIRE_ehr_21/ws_ehr_share/install')
with socket.socket() as sock:
    if sock.connect_ex(('127.0.0.1',18734)) == 0:
        raise SystemExit('Port 18734 is occupied. Open the existing workbench or stop it first.')
PY
printf 'EICaP environment selector: http://127.0.0.1:18734\nChoose simulation or physical robot, then select the robot.\n'
exec .venv/bin/python tools/serve_ehr21_workbench.py "$@"
