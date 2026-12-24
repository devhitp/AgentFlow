"""Persistent background worker heartbeat and status tracking ORM model."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

WorkerStatus = Literal["starting", "idle", "busy", "draining", "stopped"]
_WORKER_STATUS_SQL = "'starting', 'idle', 'busy', 'draining', 'stopped'"


def _utc_now() -> datetime:
    return datetime.now(UTC)


class WorkerHeartbeat(Base):
    """Tracks live and historical background worker processes for stale detection."""

    __tablename__ = "worker_heartbeats"
    __table_args__ = (
        CheckConstraint(f"status IN ({_WORKER_STATUS_SQL})", name="status_valid"),
        CheckConstraint("processed_jobs >= 0", name="processed_nn"),
        CheckConstraint("failed_jobs >= 0", name="failed_nn"),
        CheckConstraint("concurrency >= 1", name="concurrency_pos"),
        Index("ix_worker_hb_status_last", "status", "last_heartbeat_at"),
    )

    worker_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="starting")
    current_job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    current_execution_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    processed_jobs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_jobs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        server_default=func.now(),
        nullable=False,
    )
    last_heartbeat_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        server_default=func.now(),
        nullable=False,
    )
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<WorkerHeartbeat id={self.worker_id!r} status={self.status!r} "
            f"processed={self.processed_jobs}>"
        )
