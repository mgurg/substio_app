FROM python:3.12-slim-bookworm

# Install system dependencies in a single layer
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        curl \
        ca-certificates && \
    rm -rf /var/lib/apt/lists/* && \
    apt-get clean

# Create a non-privileged user that the app will run under.
# See https://docs.docker.com/go/dockerfile-user-best-practices/
ARG UID=10001
RUN adduser \
    --disabled-password \
    --gecos "" \
    --home "/nonexistent" \
    --shell "/sbin/nologin" \
    --no-create-home \
    --uid "${UID}" \
    appuser

WORKDIR /src

# Install uv.
COPY --from=ghcr.io/astral-sh/uv:0.10 /uv /bin/uv
ENV UV_PYTHON_PREFERENCE=only-system

# Copy dependency files first
COPY --chown=appuser:appuser pyproject.toml uv.lock ./

RUN uv sync --frozen --no-cache --no-dev

USER appuser

# Install the application dependencies.
COPY --chown=appuser:appuser ./app /src/app
COPY --chown=appuser:appuser ./migrations /src/migrations
COPY --chown=appuser:appuser ./alembic.ini /src/alembic.ini
COPY --chown=appuser:appuser ./logs /src/logs

EXPOSE 5000

HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 \
    CMD ["curl", "--fail", "--silent", "--show-error", "http://127.0.0.1:5000/health"]

# Run the application.
CMD ["/src/.venv/bin/fastapi", "run", "/src/app/main.py", "--port", "5000", "--forwarded-allow-ips=*"]
