FROM python:3.12-slim

# uv binary from the official image: fast, reproducible installs from uv.lock
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /code

# Install dependencies first (cached layer), source later.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY scripts ./scripts

ENV PATH="/code/.venv/bin:$PATH" \
    DATA_DIR=/code/data \
    # fastembed downloads ONNX models here on first use; a volume keeps them across restarts
    FASTEMBED_CACHE_PATH=/code/data/models

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
