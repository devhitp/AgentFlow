"""Durable database-backed evaluation job queue ORM model."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.evaluation_run import EvaluationRun

EvalJobStatus = Literal["queued", "claimed", "running", "completed", "failed", "cancelled"]
EVAL_JOB_STATUSES: tuple[str, ...] = (
    "queued",
    "claimed",
    "running",
    "completed",
    "failed",
    "cancelled",
)
_JOB_STATUSES_SQL = ", ".join(f"'{s}'" for s in EVAL_JOB_STATUSES)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class EvaluationJob(Base):
    """Durable batch evaluation job mirroring WorkflowExecutionJob lease semantics."""

    __tablename__ = "evaluation_jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["run_id", "owner_id"],
            ["evaluation_runs.id", "evaluation_runs.owner_id"],
            name="fk_eval_jobs_run_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint(f"status IN ({_JOB_STATUSES_SQL})", name="status_valid"),
        CheckConstraint("attempt_count >= 0", name="attempt_count_nn"),
        CheckConstraint("max_attempts >= 1", name="max_attempts_pos"),
        Index("ix_eval_jobs_status_available", "status", "available_at"),
        Index("ix_eval_jobs_status_lease", "status", "lease_expires_at"),
        Index("ix_eval_jobs_owner_run", "owner_id", "run_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    worker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        server_default=func.now(),
        nullable=False,
    )
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        onupdate=_utc_now,
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped[EvaluationRun] = relationship(
        back_populates="jobs",
        foreign_keys=[run_id],
        overlaps="owner_id",
    )

    def __repr__(self) -> str:
        return (
            f"<EvaluationJob id={self.id!s} run_id={self.run_id!s} "
            f"status={self.status!r} attempt={self.attempt_count}>"
        )
