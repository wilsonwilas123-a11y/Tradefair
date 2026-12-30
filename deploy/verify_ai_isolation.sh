#!/usr/bin/env bash
# Verify from OUTSIDE the private AI network that the AI service port is unreachable.
#
# Run on the Docker host after `docker compose -f deploy/docker-compose.prod.yml up -d`.
# It starts a throwaway container on the default network (the one nginx and the host-facing
# edge live on). That container is not a member of the `ai` network, so every attempt below
# must fail at the TCP connect, before any HTTP or service-key check is reached.
#
# A check that only proves "401 without a key" would pass even if the port were published.
# So this script refuses on connect, not on auth.
set -euo pipefail

# Compose names the project after the directory of the compose file (here: "deploy"), so the networks
# are "deploy_default" and "deploy_ai". Override with COMPOSE_PROJECT_NAME if the stack was started with one.
PROJECT="${COMPOSE_PROJECT_NAME:-deploy}"
COMPOSE_FILE="$(cd "$(dirname "$0")" && pwd)/docker-compose.prod.yml"
DEFAULT_NET="${PROJECT}_default"
AI_NET="${PROJECT}_ai"
PORT=8100
PROBE_IMAGE="${PROBE_IMAGE:-alpine:3.20}"

fail() { echo "FAIL: $*" >&2; exit 1; }

# 1. Static: nothing on the host, and no published port for the ai service.
published="$(docker compose -f "$COMPOSE_FILE" config --format json | python3 -c 'import json,sys; s=json.load(sys.stdin)["services"]["ai"]; print(len(s.get("ports",[])) + len(s.get("expose",[])))')"
[ "$published" = "0" ] || fail "ai service declares ports/expose in compose"

# 2. Host side: nothing listens on port 8100 on the host interfaces.
if (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; then
  fail "host port $PORT is open on 127.0.0.1"
fi
if command -v ss >/dev/null && ss -ltn | awk '{print $4}' | grep -Eq "[:.]${PORT}$"; then
  fail "something on the host is listening on port $PORT"
fi
echo "ok  host: port $PORT not listening"

# 3. Find the ai container's address on the private network, so we can connect by IP too.
AI_CID="$(docker compose -f "$COMPOSE_FILE" ps -q ai)"
[ -n "$AI_CID" ] || fail "ai container is not running"
AI_IP="$(docker inspect -f "{{with index .NetworkSettings.Networks \"$AI_NET\"}}{{.IPAddress}}{{end}}" "$AI_CID")"
[ -n "$AI_IP" ] || fail "could not read the ai container's IP on $AI_NET"

# 4. From the default network: connect by service name and by IP. Both must fail at TCP connect.
probe() {
  docker run --rm --network "$DEFAULT_NET" "$PROBE_IMAGE" \
    sh -c "nc -z -w 3 $1 $PORT" >/dev/null 2>&1
}
if probe ai; then fail "default-network container reached ai:$PORT by name"; fi
echo "ok  default network -> ai:$PORT by name: connect refused or not resolvable"
if probe "$AI_IP"; then fail "default-network container reached $AI_IP:$PORT"; fi
echo "ok  default network -> $AI_IP:$PORT by IP: connect failed"

# 5. Positive control: a member of the ai network CAN connect. Without this, the checks
#    above would also pass if the service were simply down.
if ! docker run --rm --network "$AI_NET" "$PROBE_IMAGE" sh -c "nc -z -w 3 ai $PORT" >/dev/null 2>&1; then
  fail "positive control failed: ai network member cannot reach ai:$PORT (service down?)"
fi
echo "ok  ai network -> ai:$PORT: connect succeeds (control)"

echo "PASS: AI service is reachable only on the private network."
