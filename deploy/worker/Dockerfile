# ALFRED cloud worker: the same code as the PC app, run headless.
#
# It runs only the background checks you choose on the PC, then sends alerts
# to your phone. It has no chat, no approvals and no AI keys. Build it from
# the repository root:
#
#   docker compose -f deploy/worker/docker-compose.yml build
#
# Base image pinned to the same digest as deploy/docker/Dockerfile.
FROM python:3.12.16-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df

WORKDIR /app

# Dependencies first, straight from the committed lockfile (no re-resolution),
# so this layer stays cached when only the code changes.
COPY pyproject.toml uv.lock README.md ./
RUN pip install --no-cache-dir uv && \
    uv export --frozen --no-dev --extra server --extra alfred --no-emit-project \
        > requirements.txt && \
    uv pip install --system --no-deps -r requirements.txt

# The package and the files its build bundles (pyproject force-include).
COPY src/ src/
COPY scripts/install scripts/install
COPY deploy/windows deploy/windows
COPY configs/openjarvis/examples configs/openjarvis/examples
RUN uv pip install --system --no-deps . && \
    rm -rf /root/.cache

# An unprivileged user; it writes only to /data.
RUN groupadd --system --gid 10001 alfred && \
    useradd --system --uid 10001 --gid alfred --no-create-home alfred && \
    mkdir -p /data && chown alfred:alfred /data
USER alfred

ENV ALFRED_WORKER_HOME=/data \
    OPENJARVIS_DISABLE_ANALYTICS=1 \
    PYTHONUNBUFFERED=1
VOLUME ["/data"]
EXPOSE 8100

HEALTHCHECK --interval=60s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8100/healthz', timeout=4)"

ENTRYPOINT ["python", "-m", "openjarvis.modules.worker"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8100"]
