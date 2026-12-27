#!/usr/bin/env bash
# Boot a throwaway beta server + DB and run the live security probes.
# Usage: scripts/run_security_smoke.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
exec .venv/bin/python ../scripts/security_smoke.py "$@"
