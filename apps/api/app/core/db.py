import os
import uuid
from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Annotated, Any

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


@lru_cache
def get_engine() -> AsyncEngine | None:
    """One engine per process. Returns None when no database is configured."""
    settings = get_settings()
    if not settings.database_url:
        return None
    pooling: dict[str, Any] = (
        # Vercel runs many short-lived function instances (it sets VERCEL=1): no pooling here,
        # Supabase's pooler does it.
        {"poolclass": NullPool}
        if os.environ.get("VERCEL")
        # A long-running server (your PC, a VM, a container) keeps a few connections open, so a request
        # doesn't pay for a new encrypted connection to the database every time. Kept small (at most 4)
        # because Supabase's session pooler (port 5432) allows only about 15 connections in total; on a PC,
        # prefer its transaction pooler (port 6543), which shares connections and has no such limit.
        else {
            "pool_size": 2,
            "max_overflow": 2,
            "pool_timeout": 15,
            "pool_pre_ping": True,
            "pool_recycle": 120,
        }
    )
    return create_async_engine(
        settings.database_url,
        **pooling,
        # Supabase's transaction pooler (used on Vercel) shares connections between requests, so no
        # prepared statement may be cached or reused by name.
        connect_args={
            "statement_cache_size": 0,
            "prepared_statement_cache_size": 0,
            "prepared_statement_name_func": lambda: f"__asyncpg_{uuid.uuid4()}__",
            "timeout": 10,  # seconds to wait for a connection before giving up
        },
    )


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession] | None:
    engine = get_engine()
    if engine is None:
        return None
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one database session per request."""
    sessionmaker = get_sessionmaker()
    if sessionmaker is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database is not configured.")
    async with sessionmaker() as session:
        yield session


DbSession = Annotated[AsyncSession, Depends(get_db)]
