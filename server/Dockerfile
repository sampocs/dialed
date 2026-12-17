FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY dialed_api ./dialed_api
COPY scripts ./scripts
RUN uv sync --frozen --no-dev
CMD ["sh", "-c", "uv run --no-dev uvicorn dialed_api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
