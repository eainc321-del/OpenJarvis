# A shared, hosted ALFRED for family business workspaces (ADR 0021).
#
# The same app as the PC, with sign-in turned on by ALFRED_HOSTED=1. It never
# holds the owner's Personal workspace or health data. Build it from the
# repository root:
#
#   docker compose -f deploy/hosted/docker-compose.yml build

# 1. The app's screens.
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 2. The server. Base image pinned to the same digest as deploy/docker/Dockerfile.
FROM python:3.12.16-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN pip install --no-cache-dir uv && \
    uv export --frozen --no-dev --extra server --extra alfred --no-emit-project \
        > requirements.txt && \
    uv pip install --system --no-deps -r requirements.txt
COPY src/ src/
COPY scripts/install scripts/install
COPY deploy/windows deploy/windows
COPY configs/openjarvis/examples configs/openjarvis/examples
COPY --from=web /src/openjarvis/server/static src/openjarvis/server/static
RUN uv pip install --system --no-deps . && rm -rf /root/.cache

RUN groupadd --system --gid 10001 alfred && \
    useradd --system --uid 10001 --gid alfred --no-create-home alfred && \
    mkdir -p /data /backups && chown alfred:alfred /data /backups
USER alfred

ENV OPENJARVIS_HOME=/data \
    OPENJARVIS_SECRETS=file \
    OPENJARVIS_DISABLE_ANALYTICS=1 \
    ALFRED_HOSTED=1 \
    PYTHONUNBUFFERED=1
VOLUME ["/data", "/backups"]
EXPOSE 8000

HEALTHCHECK --interval=60s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"

CMD ["jarvis", "serve", "--host", "0.0.0.0", "--port", "8000"]
