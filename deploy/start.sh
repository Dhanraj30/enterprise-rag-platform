#!/bin/sh
# Container entrypoint: one image, several roles (docker-compose services, Render).
#   init        schema migrations + demo tenants/keys + corpus upload (the worker indexes it). Idempotent: run it on
#               every start; existing keys and documents are skipped, files lost by an ephemeral disk are restored.
#   api         the HTTP API on $PORT (Render sets it; default 8000)
#   worker      the ingestion worker
#   all-in-one  init, then api; with EMBEDDED_WORKER=true the API process also indexes (Render free: no workers)
#   anything else is run as a command, e.g. `docker compose run --rm api python -m scripts.eval_retrieval`
set -e
case "${1:-api}" in
  init)
    alembic upgrade head
    python -m scripts.seed
    python -m scripts.ingest_corpus --no-wait
    ;;
  api)
    exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
    ;;
  worker)
    exec python -m app.worker
    ;;
  all-in-one)
    "$0" init
    exec "$0" api
    ;;
  *)
    exec "$@"
    ;;
esac
