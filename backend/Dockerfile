# syntax=docker/dockerfile:1.7
#
# MediDesk AI API image (FastAPI + Alembic + background AI worker thread).
# Build (from the repository root):  docker build -t medidesk-api:<version> backend
# Normally built by deploy/docker-compose.prod.yml. No secrets are baked in: every setting
# comes from the environment at run time (deploy/.env.production).

ARG PYTHON_IMAGE=python:3.12-slim-trixie
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.5

FROM ${UV_IMAGE} AS uv

# ---------------------------------------------------------------- build stage
FROM ${PYTHON_IMAGE} AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
COPY pyproject.toml uv.lock ./
# Exactly the locked versions, production dependencies only (no pytest/ruff/httpx).
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# -------------------------------------------------------------- runtime stage
FROM ${PYTHON_IMAGE} AS runtime

# PDF font. The PDF code uses ONE TrueType font for all text, so it must contain both Latin
# and Devanagari (Windows uses Nirmala UI, which Linux containers do not have).
# Noto Sans Devanagari was tested and rejected: it has no Latin letters (English text would
# vanish). GNU FreeSans (GPLv3 + font exception, embedding allowed) covers Latin, Devanagari,
# the rupee sign and dashes, and shapes correctly with uharfbuzz. Only the one file is kept.
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-freefont-ttf \
 && mkdir -p /usr/local/share/fonts/medidesk \
 && cp /usr/share/fonts/truetype/freefont/FreeSans.ttf /usr/local/share/fonts/medidesk/ \
 && apt-get purge -y fonts-freefont-ttf \
 && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/* /usr/share/doc/* /usr/share/man/*

# Unprivileged runtime user (fixed ids so host folders can be prepared: 10001:10001).
RUN groupadd --system --gid 10001 medidesk \
 && useradd --system --uid 10001 --gid medidesk --home-dir /app --shell /usr/sbin/nologin medidesk \
 && mkdir -p /var/lib/medidesk/voice-audio \
 && chown -R medidesk:medidesk /var/lib/medidesk \
 && chmod 0700 /var/lib/medidesk/voice-audio

COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY --chown=root:root alembic.ini ./
COPY --chown=root:root alembic ./alembic
COPY --chown=root:root app ./app
COPY --chown=root:root scripts ./scripts

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_ENV=production \
    PDF_UNICODE_FONT_PATH=/usr/local/share/fonts/medidesk/FreeSans.ttf \
    VOICE_AUDIO_DIR=/var/lib/medidesk/voice-audio \
    FORWARDED_ALLOW_IPS=127.0.0.1 \
    RUN_MIGRATIONS=true

# Entrypoint commands:
#   migrate  apply migrations (with retries while the database starts), then exit 0. The
#            packaged stack runs this in its one-shot "migrate" service, the only container
#            that gets the schema owner login (MIGRATION_DATABASE_URL); "api" never gets it.
#   serve    (default) start the server. With RUN_MIGRATIONS=true (image default, for setups
#            without a migrate service) it first migrates exactly like "migrate"; the packaged
#            stack sets RUN_MIGRATIONS=false. MIGRATION_DATABASE_URL, if set, is removed from
#            the environment before uvicorn starts, so the server process never holds it.
#   other    run that command (e.g. "alembic current", "python -m scripts.setup_facility").
# One uvicorn worker on purpose: the intake rate limiter and the AI worker thread are
# per process (single-server on-premise design). Uvicorn's own access log is off because it
# would print query strings; the app writes its own path-only request log.
COPY --chmod=0755 <<'EOF' /usr/local/bin/medidesk-entrypoint
#!/bin/sh
set -eu
migrate() {
  if [ -z "${MIGRATION_DATABASE_URL:-}" ]; then
    echo "medidesk: MIGRATION_DATABASE_URL is not set; migrations run with the runtime login (single-login layout)." >&2
  fi
  attempt=1
  until alembic upgrade head; do
    if [ "$attempt" -ge 30 ]; then
      echo "medidesk: database migrations failed after $attempt attempts; giving up." >&2
      echo "medidesk: check the schema owner login (POSTGRES_OWNER_USER / POSTGRES_OWNER_PASSWORD);" >&2
      echo "medidesk: an installation from before the two-login layout needs deploy/scripts/upgrade-db-roles once." >&2
      exit 1
    fi
    echo "medidesk: migrations not applied yet (attempt $attempt); retrying in 3 s." >&2
    attempt=$((attempt + 1))
    sleep 3
  done
}
case "${1:-serve}" in
  migrate)
    migrate
    echo "medidesk: database schema is up to date."
    exit 0
    ;;
  serve)
    if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
      migrate
    fi
    unset MIGRATION_DATABASE_URL
    exec uvicorn app.main:create_app --factory \
      --host 0.0.0.0 --port 8000 --workers 1 \
      --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS}" \
      --no-access-log --no-server-header \
      --timeout-keep-alive 75 --timeout-graceful-shutdown 25
    ;;
esac
exec "$@"
EOF

USER medidesk:medidesk
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request as u; sys.exit(0 if u.urlopen('http://127.0.0.1:8000/api/v1/health/ready', timeout=4).status == 200 else 1)"]
ENTRYPOINT ["/usr/local/bin/medidesk-entrypoint"]
CMD ["serve"]
