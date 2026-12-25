# syntax=docker/dockerfile:1
FROM node:24-bookworm-slim AS console
WORKDIR /console
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM console AS console-test
RUN npm test && touch /tmp/console-tests-passed

FROM ghcr.io/astral-sh/uv:0.11.3 AS uv

# Unit tests run only with `docker build --target test .`; the default build stops at `runtime`.
FROM python:3.12-slim-bookworm AS test
WORKDIR /app
ENV UV_LINK_MODE=copy     PYTHONDONTWRITEBYTECODE=1     PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN --mount=type=bind,from=uv,source=/uv,target=/bin/uv     uv sync --locked --no-cache --no-install-project
COPY cursor_openai_adapter/ ./cursor_openai_adapter/
COPY tests/ ./tests/
COPY --from=console-test /tmp/console-tests-passed /tmp/console-tests-passed
RUN .venv/bin/ruff check . && .venv/bin/python -m pytest -q -p no:cacheprovider

FROM python:3.12-slim-bookworm AS runtime
WORKDIR /app
ENV UV_LINK_MODE=copy \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN --mount=type=bind,from=uv,source=/uv,target=/bin/uv \
    uv sync --locked --no-cache --no-dev --no-install-project \
    && groupadd --gid 10001 adapter \
    && useradd --uid 10001 --gid 10001 --home-dir /tmp --no-create-home adapter \
    && install -d -o 10001 -g 10001 /data
COPY cursor_openai_adapter/ ./cursor_openai_adapter/
COPY --from=console /console/dist/ ./cursor_openai_adapter/admin_dist/
ENV PATH="/app/.venv/bin:${PATH}" \
    ADAPTER_HOST=0.0.0.0 \
    ADAPTER_DB=/data/adapter.db \
    HOME=/tmp
USER 10001:10001
EXPOSE 8787
ENTRYPOINT ["python", "-m", "cursor_openai_adapter"]
