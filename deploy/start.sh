#!/bin/sh
# Container entrypoint: one image, several roles (docker-compose services, Render).
#   init        schema migrations + demo tenants/keys + corpus upload (the worker indexes it). Idempotent: run it on
#               every start; existing keys and documents are skipped, files lost by an ephemeral disk are restored.
#   api         the HTTP API on $PORT (Render sets it; default 8000)
#   worker      the ingestion worker
#   all-in-one  init, then api; with EMBEDDED_WORKER=true the API process also indexes (Render free: no workers)
#   anything else is run as a command, e.g. `docker compose run --rm api python -m scripts.eval_retrieval`
# init and all-in-one run in ONE Python process (scripts/boot.py): separate processes re-import the app each time,
# which cost 40-75 s apiece at 0.1 CPU.
set -e
case "${1:-api}" in
  init)
    exec python -m scripts.boot init
    ;;
  api)
    exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
    ;;
  worker)
    exec python -m app.worker
    ;;
  all-in-one)
    exec python -m scripts.boot all-in-one
    ;;
  *)
    exec "$@"
    ;;
esac
