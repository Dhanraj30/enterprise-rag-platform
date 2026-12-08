"""Container start-up in ONE Python process: migrations → demo tenants/keys → corpus upload → (optionally) the API.

    python -m scripts.boot init         # deploy/start.sh init (the compose `init` service)
    python -m scripts.boot all-in-one   # deploy/start.sh all-in-one (Render free): init, then uvicorn in-process

Why not three commands in a shell script: every Python process imports SQLAlchemy, pydantic, the app's models
and settings again. On a 0.1-CPU container (Render free) that cost 40-75 s per process (measured from the
container's log timestamps: alembic 48 s, seed 43 s, corpus check 80 s, uvicorn import 74 s), and the free plan
pays it on every wake-up from idle. Each step still gets its own event loop (asyncio.run) and disposes its engine,
exactly as when run on its own.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time

from alembic import command
from alembic.config import Config


def _step(name: str, t0: float) -> float:
    t = time.perf_counter()
    print(f"boot: {name} done in {t - t0:.1f}s", flush=True)
    return t


def init() -> None:
    from scripts import ingest_corpus, seed

    t = time.perf_counter()
    command.upgrade(Config("alembic.ini"), "head")
    t = _step("migrations", t)
    asyncio.run(seed.main())
    t = _step("seed", t)
    asyncio.run(ingest_corpus.main(wait=False))  # the worker (or the embedded worker) indexes
    _step("corpus upload", t)


def serve() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))


def main(argv: list[str]) -> None:
    role = argv[0] if argv else "init"
    if role not in ("init", "all-in-one"):
        raise SystemExit(f"usage: python -m scripts.boot init|all-in-one (got {role!r})")
    init()
    if role == "all-in-one":
        serve()


if __name__ == "__main__":
    main(sys.argv[1:])
