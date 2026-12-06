# Backend API (FastAPI). Used by docker compose (dev, with DEV_DEPS=true and live reload)
# and by Railway (root directory /backend; this file is picked up automatically).
#
# Runtime settings, all optional:
#   PORT  port to listen on (Railway injects it; default 8000)
#   HOST  bind address (default 0.0.0.0; use :: to accept IPv6 on Railway's private network)
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
# The environment lives outside /app, so mounting ./backend over /app in development
# doesn't hide it behind the host's own .venv.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1
WORKDIR /app

# Dev tools (pytest, ruff, mypy) only for local images; production images skip them.
ARG DEV_DEPS=false
COPY pyproject.toml uv.lock ./
RUN if [ "$DEV_DEPS" = "true" ]; then uv sync --frozen --no-install-project; \
    else uv sync --frozen --no-install-project --no-dev; fi
COPY . .

EXPOSE 8000
# Migrations run at start, not at build: the database is only reachable at runtime.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host \"${HOST:-0.0.0.0}\" --port \"${PORT:-8000}\""]
