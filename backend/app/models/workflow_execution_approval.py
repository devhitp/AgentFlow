"""Human-in-the-loop workflow execution approval request ORM model."""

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
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.workflow_execution import WorkflowExecution

ApprovalStatus = Literal["pending", "approved", "rejected", "expired", "cancelled"]
_APPROVAL_STATUS_SQL = "'pending', 'approved', 'rejected', 'expired', 'cancelled'"


def _utc_now() -> datetime:
    return datetime.now(UTC)


class WorkflowExecutionApproval(Base):
    """Persisted human approval request emitted by a LangGraph approval interrupt."""

    __tablename__ = "workflow_execution_approvals"
    __table_args__ = (
        UniqueConstraint("workflow_execution_id", "node_key", name="uq_wf_approvals_exec_node"),
        CheckConstraint(f"status IN ({_APPROVAL_STATUS_SQL})", name="status_valid"),
        Index("ix_wf_approvals_owner_status_created", "owner_id", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workflow_execution_id: Mapped[uuid.UUID] = mapped_column(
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
    node_key: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    context_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    decision: Mapped[str | None] = mapped_column(String(24), nullable=True)
    decision_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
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

    workflow_execution: Mapped[WorkflowExecution] = relationship(back_populates="approvals")

    def __repr__(self) -> str:
        return (
            f"<WorkflowExecutionApproval id={self.id!s} exec={self.workflow_execution_id!s} "
            f"node={self.node_key!r} status={self.status!r}>"
        )
