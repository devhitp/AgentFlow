"""Durable database-backed workflow execution queue job ORM model."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.workflow_execution import WorkflowExecution

JobType = Literal["start", "resume"]
JobStatus = Literal["queued", "claimed", "running", "completed", "failed", "cancelled"]
_JOB_TYPES_SQL = "'start', 'resume'"
_JOB_STATUS_SQL = "'queued', 'claimed', 'running', 'completed', 'failed', 'cancelled'"


def _utc_now() -> datetime:
    return datetime.now(UTC)


class WorkflowExecutionJob(Base):
    """Durable execution job supporting worker leases, heartbeats, retries, and recovery."""

    __tablename__ = "workflow_execution_jobs"
    __table_args__ = (
        CheckConstraint(f"job_type IN ({_JOB_TYPES_SQL})", name="job_type_valid"),
        CheckConstraint(f"status IN ({_JOB_STATUS_SQL})", name="status_valid"),
        CheckConstraint("attempt_count >= 0", name="attempt_count_nn"),
        CheckConstraint("max_attempts >= 1", name="max_attempts_pos"),
        Index("ix_wf_jobs_status_available", "status", "available_at"),
        Index("ix_wf_jobs_status_lease", "status", "lease_expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workflow_execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflow_executions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    job_type: Mapped[str] = mapped_column(String(24), nullable=False, default="start")
    resume_payload_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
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

    workflow_execution: Mapped[WorkflowExecution] = relationship(back_populates="jobs")

    def __repr__(self) -> str:
        return (
            f"<WorkflowExecutionJob id={self.id!s} exec={self.workflow_execution_id!s} "
            f"type={self.job_type!r} status={self.status!r} attempt={self.attempt_count}>"
        )
