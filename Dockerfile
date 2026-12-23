# syntax=docker/dockerfile:1

# Stage 1: install exact locked deps and build PEP 517 wheel with uv
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.11.17 /uv /bin/uv

WORKDIR /build
ENV UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY frontend ./frontend
RUN uv build --wheel --out-dir /dist \
    && uv pip install --no-deps --python /app/.venv/bin/python /dist/*.whl

# Stage 2: minimal numeric non-root runtime (Kubernetes runAsNonRoot compatible)
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    SERVE_FRONTEND=0 \
    HOST=0.0.0.0 \
    PORT=8000

RUN groupadd -r -g 10001 app && useradd -r -u 10001 -g 10001 -d /app app

COPY --from=builder /app/.venv /app/.venv

USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

CMD ["cinebook"]
