#!/usr/bin/env bash
# Beta runner: loads testing.env (fake keys), seeds the 7 beta accounts
# (unless arg == "serve"), then serves the backend on $BETA_PORT (default 8000).
# Usage: scripts/run_beta.sh [seed|serve]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
set -a; . ./testing.env; set +a
cd backend

if [ ! -x .venv/bin/python ]; then
  echo "Creating backend venv (first run only)..."
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi

if [ "${1:-seed}" != "serve" ]; then
  TF_SEED_ALLOW_WIPE=1 .venv/bin/python ../scripts/seed_beta.py
fi

echo "Beta backend on http://localhost:${BETA_PORT:-8000}  (API docs at /docs when APP_ENV allows)"
exec .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port "${BETA_PORT:-8000}"
