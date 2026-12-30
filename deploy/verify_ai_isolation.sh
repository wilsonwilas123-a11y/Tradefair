#!/usr/bin/env bash
# Live checks for the AI service, run on the Docker host after:
#   docker compose -f deploy/docker-compose.prod.yml up -d --build
#
# Topology under test (see docs/SECURITY_ARCHITECTURE.md section 7):
#   ai          internal: true  -> members: app (backend), ai.  No route to host or internet.
#   ai-egress  not internal     -> members: ai only.           The AI service's outbound route.
#
# A. Compose: no ports or expose on ai; the network shapes above; only app and ai on `ai`; only ai on `ai-egress`.
# B. Host side: nothing listens on 127.0.0.1:8100, and the host cannot connect to the AI service at either of
#    its addresses (the `ai` address and the `ai-egress` address). Every failure is at TCP connect.
# C. Other containers: a container on the default network (nginx) cannot connect to ai:8100 by name or by IP.
#    A member of `ai` can (positive control). A container on `ai` alone has no route to the internet.
# D. Inside the ai container: GET /health returns only {"status":"ok"}; GET /health/details refuses without the
#    service key and answers with it. The service listens on AI_HOST, its `ai` address.
# E. Inside the ai container: outbound HTTPS to Google Gemini gets an HTTP answer (via ai-egress).
# F. Inside the ai container: a model server on the host, if LM_STUDIO_BASE_URL or OLLAMA_BASE_URL names
#    host.docker.internal, answers over HTTP. Skipped when neither points there.
#
# The script exits non-zero on the first failure and never prints the service key.
set -euo pipefail

COMPOSE_FILE="$(cd "$(dirname "$0")" && pwd)/docker-compose.prod.yml"
# Compose names the project after the compose file's directory ("deploy") unless COMPOSE_PROJECT_NAME is set.
PROJECT="${COMPOSE_PROJECT_NAME:-deploy}"
DEFAULT_NET="${PROJECT}_default"
AI_NET="${PROJECT}_ai"
EGRESS_NET="${PROJECT}_ai-egress"
PORT=8100
PROBE_IMAGE="${PROBE_IMAGE:-alpine:3.20}"
GEMINI_URL="https://generativelanguage.googleapis.com/v1beta/openai/models"
INTERNET_IP="1.1.1.1"

fail() { echo "FAIL: $*" >&2; exit 1; }
compose() { docker compose -f "$COMPOSE_FILE" "$@"; }
in_ai() { compose exec -T ai sh -c "$1"; }
# TCP connect from the host, bounded so a dropped packet cannot hang the script. Returns 0 only if connected.
host_connects() { timeout 5 bash -c "exec 3<>/dev/tcp/$1/$PORT" >/dev/null 2>&1; }
# TCP connect from a throwaway container on the given network. Returns 0 only if connected.
net_connects() { docker run --rm --network "$1" "$PROBE_IMAGE" sh -c "nc -z -w 3 $2 $3" >/dev/null 2>&1; }

# ---------------------------------------------------------------- A. compose topology
CONFIG_JSON="$(compose config --format json)"
python3 - "$CONFIG_JSON" <<'PY' || fail "A: compose topology is not the expected one (see the message above)"
import json, sys
cfg = json.loads(sys.argv[1])
svc, nets = cfg["services"], cfg["networks"]
ai = svc["ai"]
if ai.get("ports") or ai.get("expose"):
    sys.exit("A: ai declares ports or expose")
if not nets["ai"].get("internal"):
    sys.exit("A: network `ai` must be internal: true")
if nets["ai-egress"].get("internal"):
    sys.exit("A: network `ai-egress` must not be internal (it is the outbound route)")
on_ai = sorted(n for n, s in svc.items() if "ai" in (s.get("networks") or {}))
on_egress = sorted(n for n, s in svc.items() if "ai-egress" in (s.get("networks") or {}))
if on_ai != ["ai", "app"]:
    sys.exit(f"A: only app and ai may join `ai`, got {on_ai}")
if on_egress != ["ai"]:
    sys.exit(f"A: only ai may join `ai-egress`, got {on_egress}")
print("ok A  compose: ai has no ports; `ai` internal (app, ai); `ai-egress` not internal (ai only)")
PY

# ---------------------------------------------------------------- B. host side
if (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; then
  fail "B: host port $PORT is open on 127.0.0.1"
fi
AI_CID="$(compose ps -q ai)"
[ -n "$AI_CID" ] || fail "B: ai container is not running"
ip_on() {
  docker inspect -f "{{with index .NetworkSettings.Networks \"$1\"}}{{.IPAddress}}{{end}}" "$AI_CID"
}
AI_IP="$(ip_on "$AI_NET")"
EGRESS_IP="$(ip_on "$EGRESS_NET")"
[ -n "$AI_IP" ] || fail "B: could not read the ai container's address on $AI_NET"
[ -n "$EGRESS_IP" ] || fail "B: could not read the ai container's address on $EGRESS_NET"
if host_connects "$EGRESS_IP"; then
  fail "B: the host connected to $EGRESS_IP:$PORT (the ai-egress address). The service must not listen there."
fi
if host_connects "$AI_IP"; then
  fail "B: the host connected to $AI_IP:$PORT (the internal ai address). Host-to-bridge routing reaches it; see the docs."
fi
echo "ok B  host: 127.0.0.1:$PORT closed; $EGRESS_IP and $AI_IP refuse TCP connect from the host"

# ---------------------------------------------------------------- C. other containers
if net_connects "$DEFAULT_NET" ai "$PORT"; then fail "C: a default-network container reached ai:$PORT by name"; fi
if net_connects "$DEFAULT_NET" "$AI_IP" "$PORT"; then fail "C: a default-network container reached $AI_IP:$PORT"; fi
echo "ok C  default network -> ai:$PORT by name and by IP: TCP connect fails"
net_connects "$AI_NET" ai "$PORT" || fail "C: positive control failed: the ai network cannot reach ai:$PORT (service down?)"
echo "ok C  positive control: a member of the ai network connects"
if net_connects "$AI_NET" "$INTERNET_IP" 443; then
  fail "C: a container on the internal ai network reached $INTERNET_IP:443. The network is not internal."
fi
echo "ok C  a container on the internal ai network has no route to the internet"

# ---------------------------------------------------------------- D. /health and /health/details
BIND="$(in_ai 'printf %s "$AI_HOST"')"
[ -n "$BIND" ] && [ "$BIND" != "0.0.0.0" ] || fail "D: the ai service binds to '$BIND', not its internal address"
body="$(in_ai "curl -fsS http://$BIND:$PORT/health")" || fail "D: GET /health did not return 200 on $BIND"
echo "$body" | python3 -c 'import json,sys; sys.exit(0 if json.load(sys.stdin)=={"status":"ok"} else 1)' \
  || fail "D: GET /health returned more than {\"status\":\"ok\"}: $body"
echo "ok D  GET /health on $BIND -> $body"

no_key="$(in_ai "curl -s -o /dev/null -w '%{http_code}' http://$BIND:$PORT/health/details")"
[ "$no_key" = "403" ] || fail "D: GET /health/details without the key returned $no_key, expected 403"
echo "ok D  GET /health/details without the key -> 403"

# The key is read from the container's own environment, so it never appears in this script's output.
with_key="$(in_ai "curl -s -o /dev/null -w '%{http_code}' -H \"X-TradeFair-Service-Key: \$AI_SERVICE_SHARED_SECRET\" http://$BIND:$PORT/health/details")"
[ "$with_key" = "200" ] || fail "D: GET /health/details with the key returned $with_key, expected 200"
echo "ok D  GET /health/details with the service key -> 200"

# ---------------------------------------------------------------- E. outbound HTTPS to Gemini (ai-egress)
gemini="$(in_ai "curl -sS -o /dev/null -w '%{http_code}' --max-time 20 $GEMINI_URL" 2>/dev/null || true)"
case "$gemini" in
  000|"") fail "E: no HTTP answer from $GEMINI_URL (DNS, egress or TLS failure)" ;;
esac
echo "ok E  outbound HTTPS to generativelanguage.googleapis.com answered HTTP $gemini"
echo "     (401 or 403 without a key is a pass: TLS and HTTP worked. Only 000 means the path is broken.)"

# ---------------------------------------------------------------- F. model server on the host (optional)
host_url="$(in_ai 'for v in "$LM_STUDIO_BASE_URL" "$OLLAMA_BASE_URL"; do case "$v" in *host.docker.internal*) echo "$v";; esac; done' 2>/dev/null | head -n1 || true)"
if [ -n "$host_url" ]; then
  code="$(in_ai "curl -s -o /dev/null -w '%{http_code}' --max-time 10 $host_url" 2>/dev/null || true)"
  case "$code" in
    000|"") fail "F: no answer from the host model server at $host_url" ;;
  esac
  echo "ok F  host model server answered HTTP $code"
else
  echo "skip F  no model server on host.docker.internal is configured"
fi

echo "PASS: AI service listens only on its internal address, is unreachable from the host and from the edge,"
echo "      /health is minimal, details need the key, and outbound HTTPS works through ai-egress."
