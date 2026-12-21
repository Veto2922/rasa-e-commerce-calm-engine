"""Async SQLAlchemy 2.0 engine, session factory, and FastAPI DB dependency."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from functools import lru_cache
from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.core.config import get_settings


def to_async_database_url(database_url: str) -> str:
    """
    Normalize a SQLAlchemy URL to use an async database driver.

    Converts sync PostgreSQL and SQLite schemes (`postgresql://`,
    `postgresql+psycopg2://`, `sqlite://`) to `asyncpg` / `aiosqlite`.
    Already-async URLs are returned unchanged.
    """
    url = database_url.strip()
    if url.startswith("postgresql+psycopg2://"):
        return url.replace("postgresql+psycopg2://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("sqlite:///") and not url.startswith("sqlite+aiosqlite:///"):
        return url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    if url.startswith("sqlite://") and not url.startswith("sqlite+aiosqlite://"):
        return url.replace("sqlite://", "sqlite+aiosqlite://", 1)
    return url


def to_sync_database_url(database_url: str) -> str:
    """
    Normalize a SQLAlchemy URL to use a sync database driver (for Alembic).

    Converts `postgresql+asyncpg://` and `sqlite+aiosqlite://` back to
    `psycopg2` / standard `sqlite`.
    """
    url = database_url.strip()
    if url.startswith("postgresql+asyncpg://"):
        return url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg2://", 1)
    if url.startswith("sqlite+aiosqlite:///"):
        return url.replace("sqlite+aiosqlite:///", "sqlite:///", 1)
    if url.startswith("sqlite+aiosqlite://"):
        return url.replace("sqlite+aiosqlite://", "sqlite://", 1)
    return url


def create_db_engine(
    database_url: str | None = None,
    *,
    echo: bool | None = None,
) -> AsyncEngine:
    """
    Create a configured async SQLAlchemy 2.0 engine.

    Args:
        database_url: Optional SQLAlchemy connection string. Defaults to
            `Settings.database_url` and is normalized to an async driver.
        echo: Optional SQL logging flag. Defaults to `Settings.debug`.

    Returns:
        Configured `AsyncEngine` instance.
    """
    settings = get_settings()
    raw_url = (database_url or settings.database_url).strip()
    if not raw_url:
        raise ValueError("Database URL must not be empty.")

    resolved_url = to_async_database_url(raw_url)
    resolved_echo = settings.debug if echo is None else echo
    engine_kwargs: dict[str, Any] = {
        "echo": resolved_echo,
        "pool_pre_ping": True,
    }
    return create_async_engine(resolved_url, **engine_kwargs)


def create_session_factory(bind: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """
    Create an async sessionmaker bound to the provided `AsyncEngine`.

    Args:
        bind: Async SQLAlchemy engine to bind created sessions to.

    Returns:
        Configured `async_sessionmaker` producing `AsyncSession` instances.
    """
    return async_sessionmaker(
        bind=bind,
        class_=AsyncSession,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


@lru_cache(maxsize=1)
def get_engine() -> AsyncEngine:
    """Return the cached application async SQLAlchemy engine."""
    return create_db_engine()


@lru_cache(maxsize=1)
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the cached application async session factory."""
    return create_session_factory(get_engine())


async def get_db() -> AsyncGenerator[AsyncSession]:
    """
    Yield a scoped `AsyncSession` for FastAPI dependency injection.

    Rolls back the active transaction if an exception propagates and always
    closes the session when the request finishes.
    """
    session_factory = get_session_factory()
    async with session_factory() as db:
        try:
            yield db
        except Exception:
            await db.rollback()
            raise
