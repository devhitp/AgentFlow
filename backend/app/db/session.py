"""Async SQLAlchemy engine and session lifecycle management."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings


class DatabaseManager:
    """Manages an async SQLAlchemy engine and session factory for an application instance."""

    def __init__(self, settings: Settings) -> None:
        engine_kwargs: dict[str, Any] = {
            "echo": settings.database_echo,
        }
        if settings.database_url.startswith("postgresql+asyncpg://"):
            engine_kwargs.update(
                pool_pre_ping=True,
                pool_size=settings.database_pool_size,
                max_overflow=settings.database_max_overflow,
            )

        self.engine: AsyncEngine = create_async_engine(settings.database_url, **engine_kwargs)
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    async def session(self) -> AsyncIterator[AsyncSession]:
        """Yield a managed AsyncSession, rolling back on unhandled errors and closing cleanly."""
        async with self.session_factory() as db_session:
            try:
                yield db_session
            except Exception:
                await db_session.rollback()
                raise

    async def dispose(self) -> None:
        """Close all pooled connections cleanly during application shutdown."""
        await self.engine.dispose()
