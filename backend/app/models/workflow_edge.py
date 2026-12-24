"""Workflow directed edge ORM model."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.workflow import Workflow


def _utc_now() -> datetime:
    return datetime.now(UTC)


class WorkflowEdge(Base):
    """Directed edge between two nodes with optional safe routing condition."""

    __tablename__ = "workflow_edges"
    __table_args__ = (
        CheckConstraint("priority >= 0", name="priority_nn"),
        CheckConstraint("source_node_key <> target_node_key", name="no_self_loop"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workflow_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workflows.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    source_node_key: Mapped[str] = mapped_column(String(64), nullable=False)
    target_node_key: Mapped[str] = mapped_column(String(64), nullable=False)
    condition: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        server_default=func.now(),
        nullable=False,
    )

    workflow: Mapped[Workflow] = relationship(back_populates="edges")

    def __repr__(self) -> str:
        return (
            f"<WorkflowEdge {self.source_node_key!r}->{self.target_node_key!r} "
            f"priority={self.priority}>"
        )
