"""Readiness check: proves the DB is reachable and the pgvector extension is installed."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session

router = APIRouter()

# "An AsyncSession, obtained by calling get_session for each request."
# Declared once here; later milestones move this alias into app/deps.py and reuse it everywhere.
DbSession = Annotated[AsyncSession, Depends(get_session)]


@router.get("/health")
async def health(session: DbSession) -> dict:
    await session.execute(text("SELECT 1"))
    result = await session.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
    pgvector_version = result.scalar_one_or_none()
    return {"status": "ok", "db": "ok", "pgvector": pgvector_version}
