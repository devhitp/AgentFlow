"""Structured workflow execution tracing event ORM model."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

ExecutionEventType = Literal[
    "execution_queued",
    "job_claimed",
    "worker_started",
    "execution_started",
    "node_started",
    "node_completed",
    "node_failed",
    "approval_requested",
    "approval_decided",
    "execution_resumed",
    "retry_scheduled",
    "lease_recovered",
    "cancellation_requested",
    "execution_cancelled",
    "execution_succeeded",
    "execution_failed",
]

ALLOWED_EVENT_TYPES: tuple[str, ...] = (
    "execution_queued",
    "job_claimed",
    "worker_started",
    "execution_started",
    "node_started",
    "node_completed",
    "node_failed",
    "approval_requested",
    "approval_decided",
    "execution_resumed",
    "retry_scheduled",
    "lease_recovered",
    "cancellation_requested",
    "execution_cancelled",
    "execution_succeeded",
    "execution_failed",
)

_EVENT_TYPES_SQL = ", ".join(f"'{et}'" for et in ALLOWED_EVENT_TYPES)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class WorkflowExecutionEvent(Base):
    """Append-only structured lifecycle event for execution tracing and auditing."""

    __tablename__ = "workflow_execution_events"
    __table_args__ = (
        CheckConstraint(f"event_type IN ({_EVENT_TYPES_SQL})", name="event_type_valid"),
        Index("ix_wf_events_exec_created", "execution_id", "created_at"),
        Index("ix_wf_events_owner_created", "owner_id", "created_at"),
        Index("ix_wf_events_type_created", "event_type", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflow_executions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    workflow_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflows.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        server_default=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"<WorkflowExecutionEvent id={self.id!s} exec={self.execution_id!s} "
            f"type={self.event_type!r}>"
        )
