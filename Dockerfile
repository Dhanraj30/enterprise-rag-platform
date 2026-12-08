FROM python:3.12-slim

# uv binary from the official image: fast, reproducible installs from uv.lock
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Run as an unprivileged user. A container escape or a malicious document parser then has no root.
RUN groupadd --system app && useradd --system --gid app --home /code --shell /usr/sbin/nologin app
WORKDIR /code
ENV PATH="/code/.venv/bin:$PATH" \
    DATA_DIR=/code/data \
    # ONNX models live in the image, not in the data volume: no download at startup, works on an ephemeral disk
    FASTEMBED_CACHE_PATH=/code/models \
    PYTHONUNBUFFERED=1

# Install dependencies first (cached layer), source later. --no-cache: uv's download cache would stay in the layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

# Only these two directories are writable by the app user. (A `chown -R /code` after copying would duplicate the
# whole venv and the models into a new layer: the image was 2.08 GB before this and --no-cache, 1.15 GB after.)
RUN mkdir -p /code/models /code/data && chown app:app /code/models /code/data
USER app

# Bake the embedding model and the cross-encoder into the image (~150 MB). Must match EMBEDDING_MODEL /
# RERANKER_MODEL at runtime; pass --build-arg to change them. Cached until these lines change.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
ARG RERANKER_MODEL=Xenova/ms-marco-MiniLM-L-6-v2
# HF_HOME: the hub client's own cache/logs go to /tmp (removed in the same layer); the models land in /code/models.
RUN HF_HOME=/tmp/hf python -c "import sys; from fastembed import TextEmbedding; \
from fastembed.rerank.cross_encoder import TextCrossEncoder; TextEmbedding(sys.argv[1]); TextCrossEncoder(sys.argv[2])" \
    "$EMBEDDING_MODEL" "$RERANKER_MODEL" && rm -rf /tmp/hf
# From here on, never reach out to Hugging Face: a hub outage must not stop a container from starting.
ENV HF_HUB_OFFLINE=1

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY scripts ./scripts
COPY deploy ./deploy
# The demo corpus (synthetic; 3 tenants, ~2 MB), loaded by `deploy/start.sh init`
COPY datasets/corpus ./datasets/corpus

EXPOSE 8000
# A bash /dev/tcp probe, not `python -c`: starting an interpreter took > 3 s on a 0.1-CPU container (Render free
# size), so the probe timed out while /health itself answered in < 0.1 s.
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
    CMD ["bash", "-c", "exec 3<>/dev/tcp/127.0.0.1/${PORT:-8000} && printf 'GET /health HTTP/1.0\\r\\nHost: localhost\\r\\n\\r\\n' >&3 && head -n1 <&3 | grep -q ' 200 '"]
ENTRYPOINT ["/code/deploy/start.sh"]
CMD ["api"]
