#!/usr/bin/env bash
# Install the TradeFair AI service on an Ubuntu 22.04/24.04 ARM64 box (Oracle Free Tier, Raspberry Pi 5,
# or any VPS in that class).
#
#   curl -fsSL https://your-server/ai_service/setup.sh | sudo bash      # no. Read it first, then:
#   sudo bash ai_service/setup.sh
#
# What it does, in order: system packages, a venv, pinned Python deps, Ollama behind loopback only, a small
# model, the whisper weights, a systemd unit. What it never does: open a port to the internet, touch the
# TradeFair database, or put a secret in a file it then commits.
#
# Idempotent — safe to run twice. Run as root (or with sudo).

set -euo pipefail

AI_DIR="${AI_DIR:-/opt/tradefair-ai}"
REPO_DIR="${REPO_DIR:-$AI_DIR/src}"
AI_USER="${AI_USER:-tradefair-ai}"
AI_PORT="${AI_PORT:-8100}"
AI_HOST="${AI_HOST:-127.0.0.1}"
OLLAMA_MODEL="${OLLAMA_MODEL:-llama3.2:3b}"
WHISPER_MODEL="${WHISPER_MODEL:-small}"
PYTHON_BIN="${PYTHON_BIN:-python3.11}"
API_BASE="${TRADEFAIR_API_BASE_URL:-http://127.0.0.1:8000/api/v1}"

log() { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31mFAIL: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "run this with sudo — it installs system packages and a systemd unit"

ARCH="$(dpkg --print-architecture)"
case "$ARCH" in
  arm64|amd64) log "architecture: $ARCH" ;;
  *) log "architecture: $ARCH — wheels exist for arm64/amd64; anything else needs a build toolchain" ;;
esac

# ---------------------------------------------------------------- system packages
log "system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
# ffmpeg is not optional: faster-whisper decodes through it, and a missing shared library shows up as an
# unexplained "could not read the recording" at the counter rather than an import error here.
apt-get install -y -qq --no-install-recommends \
  "$PYTHON_BIN" "$PYTHON_BIN"-venv git curl ca-certificates build-essential ffmpeg \
  libopenblas0 pkg-config rsync >/dev/null

# ---------------------------------------------------------------- service user
if ! id "$AI_USER" >/dev/null 2>&1; then
  log "service user $AI_USER"
  # A system account with no login shell and no home directory of its own: the assistant is not a person,
  # and it should not be able to log in as one.
  useradd --system --no-create-home --shell /usr/sbin/nologin "$AI_USER"
fi

log "directories"
install -d -o "$AI_USER" -g "$AI_USER" -m 0750 "$AI_DIR"
install -d -o "$AI_USER" -g "$AI_USER" -m 0750 "$AI_DIR/models" "$AI_DIR/tmp" "$AI_DIR/logs"
install -d -o "$AI_USER" -g "$AI_USER" -m 0750 "$REPO_DIR"

# ---------------------------------------------------------------- the code
if [ -d "$(dirname "$0")/." ]; then
  log "copying ai_service from $(dirname "$0")"
  rsync -a --delete --exclude '__pycache__' --exclude '.pytest_cache' "$(dirname "$0")/." "$REPO_DIR/ai_service/"
fi

log "virtualenv and pinned dependencies"
if [ ! -x "$AI_DIR/venv/bin/python" ]; then
  "$PYTHON_BIN" -m venv "$AI_DIR/venv"
fi
"$AI_DIR/venv/bin/pip" install --upgrade pip wheel >/dev/null
# faster-whisper pulls ctranslate2, which is the big one on ARM64 (~40 MB) and needs no compilation.
"$AI_DIR/venv/bin/pip" install -r "$REPO_DIR/ai_service/requirements.txt"

# ---------------------------------------------------------------- ollama, private
log "ollama (local only)"
if ! command -v ollama >/dev/null 2>&1; then
  curl -fsSL https://ollama.com/install.sh | sh
else
  log "ollama already installed — leaving it alone"
fi

# Bind to loopback. Ollama has no authentication at all: a box that listens on 0.0.0.0 is an open invitation
# to run models on your hardware, and on a shared host that is somebody else's electricity bill.
mkdir -p /etc/systemd/system/ollama.service.d
cat >/etc/systemd/system/ollama.service.d/tradefair.conf <<'UNIT'
[Service]
Environment="OLLAMA_HOST=127.0.0.1:11434"
Environment="OLLAMA_MODELS=/var/lib/ollama/models"
UNIT
systemctl daemon-reload
systemctl enable --now ollama >/dev/null 2>&1 || log "ollama service not started by systemd — check 'systemctl status ollama'"

if command -v ollama >/dev/null 2>&1; then
  log "pulling $OLLAMA_MODEL (several hundred MB, once)"
  sudo -u nobody env HOME=/tmp OLLAMA_HOST=127.0.0.1:11434 ollama list >/dev/null 2>&1 || true
  OLLAMA_HOST=127.0.0.1:11434 ollama pull "$OLLAMA_MODEL" || log "could not pull $OLLAMA_MODEL — voice and text still work without it"
fi

# ---------------------------------------------------------------- whisper weights, now rather than at first use
# Downloading on first voice note means the first trader to speak waits a minute for a model. Here it is a
# setup step, and it is stored where only the service user can read it.
log "whisper weights ($WHISPER_MODEL)"
"$AI_DIR/venv/bin/python" - "$WHISPER_MODEL" "$AI_DIR/models" <<'PY' || log "whisper download failed — the service will fetch it on first use"
import sys
from pathlib import Path
from huggingface_hub import snapshot_download  # noqa: F401  (bundled with faster-whisper)

model, target = sys.argv[1], Path(sys.argv[2])
snapshot_download(f"Systran/faster-whisper-{model}", local_dir=str(target / f"faster-whisper-{model}"))
print(f"downloaded faster-whisper-{model}")
PY

# ---------------------------------------------------------------- configuration
if [ ! -f "$AI_DIR/.env" ]; then
  log "writing $AI_DIR/.env — EDIT THE API URL BEFORE STARTING"
  install -m 0640 -o "$AI_USER" -g "$AI_USER" /dev/null "$AI_DIR/.env"
  {
    echo "TRADEFAIR_API_BASE_URL=$API_BASE"
    echo "OLLAMA_BASE_URL=http://127.0.0.1:11434"
    echo "OLLAMA_MODEL=$OLLAMA_MODEL"
    echo "WHISPER_MODEL=$WHISPER_MODEL"
    echo "WHISPER_MODEL_DIR=$AI_DIR/models"
    echo "AI_HOST=$AI_HOST"
    echo "AI_PORT=$AI_PORT"
    echo "AI_LOG_UNMATCHED_QUESTIONS=false"
  } >"$AI_DIR/.env"
  chmod 0640 "$AI_DIR/.env"
fi

# ---------------------------------------------------------------- systemd
log "systemd unit"
cat >/etc/systemd/system/tradefair-ai.service <<UNIT
[Unit]
Description=TradeFair AI assistant service
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$AI_USER
Group=$AI_USER
EnvironmentFile=$AI_DIR/.env
# The unit file cannot read secrets, and the venv cannot be written by the service account: both are the
# default hardening for a process that forwards other people's session tokens.
WorkingDirectory=$REPO_DIR
ExecStart=$AI_DIR/venv/bin/uvicorn ai_service.main:app --host \${AI_HOST} --port \${AI_PORT} --workers 1
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$AI_DIR/tmp $AI_DIR/logs $AI_DIR/models
MemoryMax=1200M
TasksMax=128

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable tradefair-ai >/dev/null

cat <<DONE

Installed.

  1. Edit $AI_DIR/.env — TRADEFAIR_API_BASE_URL must be the real API over https (or loopback on this box).
  2. sudo systemctl restart tradefair-ai
  3. curl http://127.0.0.1:$AI_PORT/health        (expect {"status":"ok"} and nothing else)
     Provider detail: curl -H "X-TradeFair-Service-Key: <AI_SERVICE_SHARED_SECRET>" http://127.0.0.1:$AI_PORT/health/details

The service listens on $AI_HOST only. Put it behind your existing reverse proxy with TLS if the app reaches it
from another machine — it forwards bearer tokens, so plain http across a network is not acceptable.

Run the tests:  $AI_DIR/venv/bin/python -m pytest $REPO_DIR/ai_service/tests -q
Score the sample questions:  $AI_DIR/venv/bin/python -m ai_service.eval.run_eval
DONE
