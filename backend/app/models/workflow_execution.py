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
    from app.models.workflow_step import WorkflowStep

WorkflowExecutionStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]
_STATUS_SQL = "'pending', 'running', 'succeeded', 'failed', 'cancelled'"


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
        Index(
            "ix_wf_executions_owner_wf_created",
            "owner_id",
            "workflow_id",
            "created_at",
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
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    input_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    output_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    current_node_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    total_nodes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_nodes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        server_default=func.now(),
        nullable=False,
    )

    workflow: Mapped[Workflow] = relationship(back_populates="executions")
    steps: Mapped[list[WorkflowStep]] = relationship(
        back_populates="workflow_execution",
        cascade="all, delete-orphan",
        order_by="WorkflowStep.sequence_number",
    )

    def __repr__(self) -> str:
        return (
            f"<WorkflowExecution id={self.id!s} workflow_id={self.workflow_id!s} "
            f"status={self.status!r}>"
        )
