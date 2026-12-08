# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.6 AS uv_bin
FROM python:3.12-slim-bookworm

COPY --from=uv_bin /uv /uvx /bin/

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

RUN groupadd -g 10001 sentinel \
    && useradd -u 10001 -g sentinel -m -s /usr/sbin/nologin sentinel

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /app/data \
    && chown -R sentinel:sentinel /app

COPY pyproject.toml uv.lock* ./

RUN uv sync --no-install-project

COPY . .

RUN uv sync \
    && chown -R sentinel:sentinel /app /opt/venv

USER sentinel

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1

CMD ["python", "-m", "src.main"]
