FROM ghcr.io/astral-sh/uv:0.10.5 AS uv
FROM python:3.12-slim AS dependencies
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /service
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --python /usr/local/bin/python

FROM python:3.12-slim AS runtime
WORKDIR /service
ENV PATH="/service/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=dependencies /service/.venv .venv
COPY app app
COPY migrations migrations
COPY alembic.ini .
USER 10001:10001
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log"]

FROM runtime AS test
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/tmp/test-venv UV_CACHE_DIR=/tmp/uv-cache
COPY pyproject.toml uv.lock ./
COPY tests tests
RUN uv sync --locked --no-install-project --python /usr/local/bin/python
CMD ["/tmp/test-venv/bin/python", "-m", "pytest", "-o", "cache_dir=/tmp/pytest-cache"]

FROM runtime AS service
