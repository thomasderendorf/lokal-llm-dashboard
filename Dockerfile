FROM python:3.12.16-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

ARG LLD_IMAGE_VERSION=development
LABEL org.opencontainers.image.version="${LLD_IMAGE_VERSION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LLD_TARGETS=/app/config/targets.toml \
    LLD_DATABASE=/data/dashboard.sqlite3

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --no-cache-dir . \
    && mkdir -p /app/config /data \
    && chown 10001:10001 /data

USER 10001:10001

EXPOSE 8000/tcp 8443/tcp 5514/tcp

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/healthz', timeout=3)"]

CMD ["lokal-llm-dashboard"]
