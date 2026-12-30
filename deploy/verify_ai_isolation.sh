#!/usr/bin/env bash
# Live checks for the AI service, run on the Docker host after:
#   docker compose -f deploy/docker-compose.prod.yml up -d --build
#
# A. Host side: the AI port is not published, so nothing on the host or the public edge can reach it.
# B. Other containers: a container on the default network (where nginx lives) cannot connect to ai:8100,
#    by name or by IP. Every failure must be at TCP connect, before any HTTP or key check.
# C. Inside the ai container: GET /health returns only {"status":"ok"}; GET /health/details refuses
#    without the service key and answers with it.
# D. Inside the ai container: outbound HTTPS to Google Gemini completes a TLS handshake and gets an HTTP answer.
#
# The script exits non-zero on the first failure and never prints the service key.
set -euo pipefail

COMPOSE_FILE="$(cd "$(dirname "$0")" && pwd)/docker-compose.prod.yml"
# Compose names the project after the compose file's directory ("deploy") unless COMPOSE_PROJECT_NAME is set.
PROJECT="${COMPOSE_PROJECT_NAME:-deploy}"
DEFAULT_NET="${PROJECT}_default"
AI_NET="${PROJECT}_ai"
PORT=8100
PROBE_IMAGE="${PROBE_IMAGE:-alpine:3.20}"
GEMINI_URL="https://generativelanguage.googleapis.com/v1beta/openai/models"

fail() { echo "FAIL: $*" >&2; exit 1; }
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
in_ai() { compose exec -T ai sh -c "$1"; }

# ---------------------------------------------------------------- A. host side
published="$(compose config --format json | python3 -c 'import json,sys; s=json.load(sys.stdin)["services"]["ai"]; print(len(s.get("ports",[])) + len(s.get("expose",[])))')"
[ "$published" = "0" ] || fail "A: the ai service declares ports or expose in compose"
if (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; then
  fail "A: host port $PORT is open on 127.0.0.1"
fi
echo "ok A  host: port $PORT is not listening, and compose publishes no ports for ai"

# ---------------------------------------------------------------- B. from outside the ai network
AI_CID="$(compose ps -q ai)"
[ -n "$AI_CID" ] || fail "B: ai container is not running"
AI_IP="$(docker inspect -f "{{with index .NetworkSettings.Networks \"$AI_NET\"}}{{.IPAddress}}{{end}}" "$AI_CID")"
[ -n "$AI_IP" ] || fail "B: could not read the ai container's IP on $AI_NET"

probe() { docker run --rm --network "$DEFAULT_NET" "$PROBE_IMAGE" sh -c "nc -z -w 3 $1 $PORT" >/dev/null 2>&1; }
if probe ai; then fail "B: a default-network container reached ai:$PORT by name"; fi
if probe "$AI_IP"; then fail "B: a default-network container reached $AI_IP:$PORT by IP"; fi
echo "ok B  default network -> ai:$PORT by name and by IP: TCP connect fails"
if ! docker run --rm --network "$AI_NET" "$PROBE_IMAGE" sh -c "nc -z -w 3 ai $PORT" >/dev/null 2>&1; then
  fail "B: positive control failed: the ai network cannot reach ai:$PORT (service down?)"
fi
echo "ok B  positive control: a member of the ai network connects"

# ---------------------------------------------------------------- C. /health and /health/details
body="$(in_ai "curl -fsS http://127.0.0.1:$PORT/health")" || fail "C: GET /health did not return 200"
echo "$body" | python3 -c 'import json,sys; sys.exit(0 if json.load(sys.stdin)=={"status":"ok"} else 1)' \
  || fail "C: GET /health returned more than {\"status\":\"ok\"}: $body"
echo "ok C  GET /health -> $body"

no_key="$(in_ai "curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:$PORT/health/details")"
[ "$no_key" = "403" ] || fail "C: GET /health/details without the key returned $no_key, expected 403"
echo "ok C  GET /health/details without the key -> 403"

# The key is read from the container's own environment, so it never appears in this script's output.
with_key="$(in_ai "curl -s -o /dev/null -w '%{http_code}' -H \"X-TradeFair-Service-Key: \$AI_SERVICE_SHARED_SECRET\" http://127.0.0.1:$PORT/health/details")"
[ "$with_key" = "200" ] || fail "C: GET /health/details with the key returned $with_key, expected 200"
echo "ok C  GET /health/details with the service key -> 200"

# ---------------------------------------------------------------- D. outbound HTTPS to Gemini
gemini="$(in_ai "curl -sS -o /dev/null -w '%{http_code}' --max-time 20 $GEMINI_URL" 2>/dev/null || true)"
case "$gemini" in
  000|"") fail "D: no HTTP answer from $GEMINI_URL (DNS, egress or TLS failure)" ;;
esac
echo "ok D  outbound HTTPS to generativelanguage.googleapis.com answered HTTP $gemini"
echo "     (401 or 403 without a key is a pass: TLS and HTTP worked. Only 000 means the path is broken.)"

echo "PASS: AI service is reachable only on the private network, /health is minimal, details need the key, and outbound HTTPS works."
