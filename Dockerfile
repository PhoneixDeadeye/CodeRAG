# Multi-stage build for optimized production image
FROM python:3.11-slim@sha256:61e01f72680f86a5279ad510818ab7b2ee9f049822589d4e34e33e044360356c AS builder

WORKDIR /app

# Install build dependencies
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    git \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install dependencies
COPY requirements-linux.lock .
RUN pip install --no-cache-dir --user --require-hashes -r requirements-linux.lock

# Production stage
FROM python:3.11-slim@sha256:61e01f72680f86a5279ad510818ab7b2ee9f049822589d4e34e33e044360356c

# Create non-root user for security
RUN useradd -m -u 1000 coderag && \
    apt-get update && \
    apt-get install -y --no-install-recommends git && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy Python dependencies from builder
COPY --from=builder /root/.local /home/coderag/.local

# Copy application code
COPY app ./app
COPY alembic.ini .

# Set environment variables
ENV PATH=/home/coderag/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    LOG_LEVEL=INFO

# Create data directory with proper permissions
RUN mkdir -p /app/data /app/logs && chown coderag:coderag /app/data /app/logs

# Switch to non-root user
USER coderag

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python -m app.core.probe /healthz

# Expose port
EXPOSE 8000

# Start server with production settings
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4", "--log-level", "info", "--proxy-headers", "--forwarded-allow-ips=*"]
