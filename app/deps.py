"""Shared FastAPI dependencies (type aliases used in route signatures)."""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentTenant, TenantContext  # noqa: F401  (re-exported for routes)
from app.config import get_settings
from app.db import get_session
from app.storage import FileStorage, LocalDiskStorage

DbSession = Annotated[AsyncSession, Depends(get_session)]


@lru_cache
def get_storage() -> FileStorage:
    return LocalDiskStorage(get_settings().data_dir / "uploads")


Storage = Annotated[FileStorage, Depends(get_storage)]
