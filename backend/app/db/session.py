"""Async SQLAlchemy engine, hardened pooling, health checks, and session lifecycle."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings

REQUIRED_TABLES: tuple[str, ...] = (
    "users",
    "agents",
    "workflows",
    "workflow_nodes",
    "workflow_edges",
    "workflow_executions",
    "workflow_steps",
    "workflow_execution_jobs",
    "workflow_execution_approvals",
    "workflow_execution_events",
    "worker_heartbeats",
    "langgraph_checkpoints",
    "evaluation_datasets",
    "evaluation_cases",
    "evaluation_suites",
    "evaluation_runs",
    "evaluation_case_results",
    "evaluation_jobs",
    "organizations",
    "organization_members",
    "audit_logs",
    "revoked_tokens",
)


class DatabaseManager:
    """Manages a single async SQLAlchemy engine and session factory per process."""

    def __init__(self, settings: Settings) -> None:
        self.dialect_name = (
            "postgresql" if settings.database_url.startswith("postgresql+asyncpg://") else "sqlite"
        )
        engine_kwargs: dict[str, Any] = {
            "echo": settings.database_echo,
            "pool_pre_ping": True,
        }
        if self.dialect_name == "postgresql":
            engine_kwargs.update(
                pool_size=settings.database_pool_size,
                max_overflow=settings.database_max_overflow,
                pool_timeout=settings.database_pool_timeout_seconds,
                pool_recycle=settings.database_pool_recycle_seconds,
                connect_args={"timeout": settings.database_connect_timeout_seconds},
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

    async def ping(self) -> tuple[bool, int | None, str | None]:
        """Verify live database connectivity without exposing credentials or internals."""
        started = time.perf_counter()
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            latency_ms = max(0, int((time.perf_counter() - started) * 1000))
            return True, latency_ms, None
        except Exception:
            return False, None, "database_unreachable"

    async def check_schema(self) -> tuple[bool, list[str]]:
        """Check that all required application tables are present in the active database."""
        try:
            async with self.engine.connect() as conn:
                existing = await conn.run_sync(lambda c: set(inspect(c).get_table_names()))
            missing = [tbl for tbl in REQUIRED_TABLES if tbl not in existing]
            return len(missing) == 0, missing
        except Exception:
            return False, list(REQUIRED_TABLES)

    async def check_pgvector(self) -> str:
        """Report pgvector status: 'available', 'missing', 'unsupported_dialect', or 'error'."""
        if self.dialect_name != "postgresql":
            return "unsupported_dialect"
        try:
            async with self.engine.connect() as conn:
                res = await conn.execute(
                    text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
                )
                return "available" if res.scalar_one_or_none() is not None else "missing"
        except Exception:
            return "error"

    def pool_status(self) -> dict[str, int | str]:
        """Return safe, non-sensitive SQLAlchemy pool statistics."""
        pool = self.engine.pool
        stats: dict[str, int | str] = {"dialect": self.dialect_name}
        for attr in ("size", "checkedin", "checkedout", "overflow"):
            fn = getattr(pool, attr, None)
            if callable(fn):
                try:
                    stats[attr] = int(fn())
                except Exception:
                    continue
        return stats

    async def dispose(self) -> None:
        """Close all pooled connections cleanly during application shutdown."""
        await self.engine.dispose()
