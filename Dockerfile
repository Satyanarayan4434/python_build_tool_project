# syntax=docker/dockerfile:1

# Stage 1: build wheel with PEP 517 build tool
FROM python:3.12-slim AS builder
WORKDIR /build

COPY pyproject.toml README.md ./
COPY src ./src
COPY frontend ./frontend

RUN pip install --no-cache-dir build==1.2.2.post1 \
    && python -m build --wheel --outdir /dist

# Stage 2: minimal non-root runtime
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SERVE_FRONTEND=0 \
    HOST=0.0.0.0 \
    PORT=8000

RUN groupadd -r app && useradd -r -g app -d /app app

COPY --from=builder /dist/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl && rm -f /tmp/*.whl

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

CMD ["cinebook"]
