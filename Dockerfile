# syntax=docker/dockerfile:1

# Multi-stage Dockerfile for VoiceDesk
# - Stage 1: Build with uv
# - Stage 2: Production runtime

# Build stage
FROM python:3.12-slim AS builder

WORKDIR /build

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy dependency files and package metadata
COPY pyproject.toml README.md ./
COPY app/ ./app/
COPY agent/ ./agent/

# Create virtual environment and install dependencies
RUN uv venv /opt/venv
ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install production dependencies (hatchling needs README.md and source)
RUN uv pip install --no-cache .

# Copy remaining files for runtime
COPY alembic/ ./alembic/
COPY alembic.ini ./

# Production stage
FROM python:3.12-slim AS production

# Create non-root user
RUN groupadd --gid 1000 voicedesk \
    && useradd --uid 1000 --gid voicedesk --shell /bin/bash --create-home voicedesk

WORKDIR /app

# Copy virtual environment from builder
COPY --from=builder /opt/venv /opt/venv
ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy application code
COPY --from=builder /build/app ./app
COPY --from=builder /build/agent ./agent
COPY --from=builder /build/alembic ./alembic
COPY --from=builder /build/alembic.ini ./

# Copy scripts
COPY scripts/ ./scripts/

# Set ownership
RUN chown -R voicedesk:voicedesk /app

# Switch to non-root user
USER voicedesk

# Environment
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV APP_ENV=production

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import httpx; httpx.get('http://localhost:8000/healthz', timeout=5).raise_for_status()"

EXPOSE 8000

# Run with uvicorn
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
