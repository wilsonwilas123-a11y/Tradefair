#!/usr/bin/env bash
# Boot the beta backend on a throwaway DB and diff docs/API_DOCUMENTATION.md
# against the live OpenAPI schema.
# Usage: scripts/run_docs_smoke.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
exec .venv/bin/python ../scripts/docs_smoke.py "$@"
