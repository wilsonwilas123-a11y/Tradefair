#!/usr/bin/env bash
# Frontend beta: loads testing.env so EXPO_PUBLIC_* values are inlined by Expo,
# then starts Metro. Backend must be running (scripts/run_beta.sh) and the
# phone/emulator must reach this machine — for a physical phone on the same
# network, set the API base URL in the app to your machine's LAN IP.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
set -a; . "$ROOT/testing.env"; set +a
cd "$ROOT/frontend"
if [ ! -d node_modules ]; then
  npm install --ignore-scripts
fi
exec npx expo start "$@"
