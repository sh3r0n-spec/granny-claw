#!/usr/bin/env bash
# Start Granny Claw, then open http://127.0.0.1:48100
set -euo pipefail
cd "$(dirname "$0")"
[ -f .runtime/openclaw/openclaw.json ] || { echo "Run ./setup.sh first"; exit 1; }
openshell status >/dev/null 2>&1 || { echo "OpenShell does not answer. Try: systemctl --user restart openshell-gateway"; exit 1; }
exec python3 granny.py serve
