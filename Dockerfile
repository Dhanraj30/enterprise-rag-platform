FROM python:3.12-slim

# uv binary from the official image: fast, reproducible installs from uv.lock
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Run as an unprivileged user. A container escape or a malicious document parser then has no root.
RUN groupadd --system app && useradd --system --gid app --home /code --shell /usr/sbin/nologin app
WORKDIR /code

# Install dependencies first (cached layer), source later.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY scripts ./scripts

RUN mkdir -p /code/data && chown -R app:app /code
USER app

ENV PATH="/code/.venv/bin:$PATH" \
    DATA_DIR=/code/data \
    # fastembed downloads ONNX models here on first use; a volume keeps them across restarts
    FASTEMBED_CACHE_PATH=/code/data/models \
    PYTHONUNBUFFERED=1

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status==200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
