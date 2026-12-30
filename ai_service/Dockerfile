# TradeFair AI service.
#
# Multi-stage: the builder compiles wheels, the runtime carries only what a request needs. Two deliberate
# omissions: no database client (this service must never open a connection to traders' data) and no model
# weights baked into the image.
#
# Models are 1.5 GB+ for whisper-small and several GB for the LLM. Putting them in the image would make every
# deploy a multi-gigabyte pull, and the cache directory is where they belong — mounted, kept across restarts,
# and downloadable once.
#
#   docker build -t tradefair-ai:0.1.0 ai_service/
#
# This service is INTERNAL ONLY. It must never be published to a host port: no `-p` mapping, no `ports:`
# entry, no `EXPOSE`. The backend reaches it over a private Docker network (see deploy/docker-compose.prod.yml,
# service `ai`), and nothing else joins that network. The service-key check stays on as defence in depth, so a
# compromised neighbour on the network still cannot call it freely; it is not a substitute for isolation.

FROM python:3.12-slim-bookworm AS builder

RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY requirements.txt ./
# --prefix keeps the site tree separable; the runtime stage copies it wholesale, which is what makes the final
# image free of compilers and headers.
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


FROM python:3.12-slim-bookworm

# ffmpeg: faster-whisper decodes audio through it. Without it, every voice note fails with an error that reads
# like a bad recording rather than a missing library.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg curl \
 && rm -rf /var/lib/apt/lists/*

COPY --from=builder /install /usr/local

# Non-root, and not the default 1000: this container forwards session tokens, so it should be easy to tell
# apart from the other workloads on a shared host when somebody audits ownership.
RUN useradd --system --uid 995 --no-create-home --shell /usr/sbin/nologin tradefair-ai \
 && install -d -o tradefair-ai -g tradefair-ai /app /var/lib/tradefair-ai/models

WORKDIR /app
# The parent directory matters: ai_service is imported as a package, so its parent must be on the path.
COPY . /app/ai_service/
ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    AI_HOST=0.0.0.0 \
    AI_PORT=8100 \
    HOME=/var/lib/tradefair-ai \
    WHISPER_MODEL_DIR=/var/lib/tradefair-ai/models

USER tradefair-ai

# No EXPOSE: the port is reachable on the private network only, which is set in compose, not here.

# No external service is reachable from a build, so health is liveness only: it proves the process imports,
# the config parsed, and the routes exist. Backend reachability is proven by the first real question.
# Probe the address the service actually listens on. In compose that is its internal-network address (AI_HOST);
# only the bare 0.0.0.0 default falls back to loopback.
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD sh -c 'h="${AI_HOST}"; [ "$h" = "0.0.0.0" ] && h=127.0.0.1; curl -fsS "http://$h:${AI_PORT}/health"' || exit 1

CMD ["sh", "-c", "uvicorn ai_service.main:app --host \"$AI_HOST\" --port \"$AI_PORT\" --workers \"${AI_WORKERS:-1}\""]
