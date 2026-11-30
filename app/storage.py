"""File storage behind a small interface.

MVP: local disk (a Docker volume). Later: S3 with the same interface. Callers never touch paths or
boto3 directly, so swapping the backend is a one-file change (spec 4.1 "storage interface").

Object keys are tenant-prefixed: `<tenant_id>/<document_id>/v<version>/<safe-filename>`.
Prefixing by tenant makes per-tenant deletion/export a prefix operation, on disk or in S3.
"""

import re
from pathlib import Path
from typing import Protocol
from uuid import UUID

import aiofiles

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str, max_len: int = 120) -> str:
    """Strip directories and anything that is not a plain filename character ('../' attacks, spaces, unicode)."""
    base = Path(name).name  # drops any directory components
    cleaned = _SAFE_NAME.sub("_", base).strip("._") or "file"
    return cleaned[:max_len]


def object_key(tenant_id: UUID, document_id: UUID, version: int, filename: str) -> str:
    return f"{tenant_id}/{document_id}/v{version}/{safe_filename(filename)}"


class FileStorage(Protocol):
    async def put(self, key: str, data: bytes) -> None: ...
    async def get(self, key: str) -> bytes: ...
    async def delete(self, key: str) -> None: ...


class LocalDiskStorage:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:  # defence in depth against path traversal
            raise ValueError(f"Object key escapes storage root: {key!r}")
        return path

    async def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(path, "wb") as f:
            await f.write(data)

    async def get(self, key: str) -> bytes:
        async with aiofiles.open(self._path(key), "rb") as f:
            return await f.read()

    async def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
