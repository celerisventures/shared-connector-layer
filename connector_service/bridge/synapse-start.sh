#!/bin/bash
# Registration on this homeserver stays closed. The signing material stays in the volume.
set -euo pipefail

if [[ ! -f /data/homeserver.yaml ]]; then
  /start.py generate
fi

python3 - <<'PY'
from pathlib import Path

path = Path("/data/homeserver.yaml")
lines = []
found = False
for line in path.read_text().splitlines():
    if line.startswith("enable_registration:"):
        lines.append("enable_registration: false")
        found = True
    else:
        lines.append(line)
if not found:
    lines.append("enable_registration: false")
body = "\n".join(lines) + "\n"
registration = Path("/bridge/registration.yaml")
if registration.is_file() and "app_service_config_files:" not in body:
    body += "app_service_config_files:\n  - /bridge/registration.yaml\n"
path.write_text(body)
PY

exec /start.py
