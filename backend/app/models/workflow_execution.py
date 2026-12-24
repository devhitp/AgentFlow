"""Workflow execution persistence ORM model."""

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
    from app.models.workflow import Workflow
    from app.models.workflow_execution_approval import WorkflowExecutionApproval
    from app.models.workflow_execution_job import WorkflowExecutionJob
    from app.models.workflow_step import WorkflowStep

WorkflowExecutionStatus = Literal[
    "pending",
    "queued",
    "running",
    "awaiting_approval",
    "cancel_requested",
    "succeeded",
    "failed",
    "cancelled",
]
_STATUS_SQL = (
    "'pending', 'queued', 'running', 'awaiting_approval', "
    "'cancel_requested', 'succeeded', 'failed', 'cancelled'"
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class WorkflowExecution(Base):
    """Persisted execution record for a single LangGraph workflow run."""

    __tablename__ = "workflow_executions"
    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUS_SQL})", name="status_valid"),
        CheckConstraint("total_nodes >= 0", name="total_nodes_nn"),
        CheckConstraint("completed_nodes >= 0", name="completed_nodes_nn"),
        CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="duration_ms_nn"),
        CheckConstraint("attempt_count >= 0", name="attempt_count_nn"),
        CheckConstraint("max_attempts >= 1", name="max_attempts_pos"),
        Index(
            "ix_wf_executions_owner_wf_created",
            "owner_id",
            "workflow_id",
            "created_at",
        ),
        Index(
            "uq_wf_executions_idempotency",
            "owner_id",
            "workflow_id",
            "idempotency_key",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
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
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    checkpoint_thread_id: Mapped[str | None] = mapped_column(
        String(128), unique=True, index=True, nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    input_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    output_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    current_node_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    total_nodes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_nodes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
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

    workflow: Mapped[Workflow] = relationship(back_populates="executions")
    steps: Mapped[list[WorkflowStep]] = relationship(
        back_populates="workflow_execution",
        cascade="all, delete-orphan",
        order_by="WorkflowStep.sequence_number",
    )
    jobs: Mapped[list[WorkflowExecutionJob]] = relationship(
        back_populates="workflow_execution",
        cascade="all, delete-orphan",
    )
    approvals: Mapped[list[WorkflowExecutionApproval]] = relationship(
        back_populates="workflow_execution",
        cascade="all, delete-orphan",
        order_by="WorkflowExecutionApproval.created_at",
    )

    def __repr__(self) -> str:
        return (
            f"<WorkflowExecution id={self.id!s} workflow_id={self.workflow_id!s} "
            f"status={self.status!r}>"
        )
