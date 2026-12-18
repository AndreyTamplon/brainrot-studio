# Use the same base on both stages. Node is only needed to compile the web client.
FROM python:3.12-slim-bookworm AS frontend
WORKDIR /ui
ARG TARGETARCH
RUN set -eu; case "$TARGETARCH" in \
    arm64) arch=arm64; sha=0f3550d58d45e5d3cf7103d9e3f69937f09fe82fb5dd474c66a5d816fa58c9ee ;; \
    amd64) arch=x64; sha=9a6bc82f9b491279147219f6a18add1e18424dce90d41d2a5fcd69d4924ba3aa ;; \
    *) exit 1 ;; esac; \
    python -c "import urllib.request as u; u.urlretrieve('https://nodejs.org/dist/v22.22.1/node-v22.22.1-linux-$arch.tar.xz','node.tar.xz')"; \
    echo "$sha  node.tar.xz" | sha256sum -c -; \
    python -m tarfile -e node.tar.xz /tmp; \
    mv "/tmp/node-v22.22.1-linux-$arch" /opt/node
ENV PATH="/opt/node/bin:$PATH"
COPY frontend/package*.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
RUN apt-get -o Acquire::Retries=3 update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core curl \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv==0.8.22
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY brainrot/ ./brainrot/
COPY scripts/ ./scripts/
COPY --from=frontend /ui/dist ./frontend/dist
RUN useradd --create-home --uid 1000 studio && mkdir -p /app/data && chown studio:studio /app/data
USER studio
ENV DATA_DIR=/app/data PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=25s CMD curl -f http://localhost:8000/api/health || exit 1
CMD ["uvicorn", "brainrot.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--timeout-graceful-shutdown", "10"]
