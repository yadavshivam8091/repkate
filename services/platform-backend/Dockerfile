# syntax=docker/dockerfile:1

# ---- builder ---------------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install build deps and the package into a venv we can copy to the runtime.
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY pyproject.toml README.md ./
COPY src ./src
# Install the project (core deps only; add extras per deployment, e.g. ".[s3]").
RUN pip install --upgrade pip && pip install .

# ---- runtime ---------------------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# Non-root runtime user.
RUN useradd --create-home --uid 10001 appuser

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /app/src ./src
COPY alembic.ini ./
COPY alembic ./alembic
# Self-hosted provider brand icons, served by /api/v1/capabilities/icons/{c}.
# Without these the endpoint has nothing to serve and every icon 404s, since the
# catalog deliberately records no third-party CDN URL to fall back to.
COPY icons ./icons

USER appuser

EXPOSE 8000

CMD ["uvicorn", "repkate_backend.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
