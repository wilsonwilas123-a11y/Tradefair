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
#   docker run -d --name tradefair-ai \
#     --env-file /etc/tradefair/ai.env \
#     -v /var/lib/tradefair-ai/models:/var/lib/tradefair-ai/models \
#     -p 127.0.0.1:8100:8100 \
#     tradefair-ai:0.1.0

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

EXPOSE 8100

# No external service is reachable from a build, so health is liveness only: it proves the process imports,
# the config parsed, and the routes exist. Backend reachability is proven by the first real question.
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD curl -fsS "http://127.0.0.1:${AI_PORT}/health" || exit 1

CMD ["sh", "-c", "uvicorn ai_service.main:app --host \"$AI_HOST\" --port \"$AI_PORT\" --workers \"${AI_WORKERS:-1}\""]
