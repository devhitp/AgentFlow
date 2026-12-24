"""Persisted tool-call record linked to an AgentExecution."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.execution import AgentExecution


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AgentExecutionToolCall(Base):
    """Audit record for a single validated/attempted tool call during an execution."""

    __tablename__ = "agent_execution_tool_calls"
    __table_args__ = (
        CheckConstraint("round_number >= 1", name="round_number_positive"),
        CheckConstraint("sequence_number >= 1", name="sequence_number_positive"),
        CheckConstraint("status IN ('succeeded', 'failed')", name="status_valid"),
        CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="duration_ms_nn"),
        Index(
            "ix_agent_exec_tool_calls_exec_seq",
            "execution_id",
            "sequence_number",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agent_executions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    arguments_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    output_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        server_default=func.now(),
        nullable=False,
    )

    execution: Mapped[AgentExecution] = relationship(back_populates="tool_calls")

    def __repr__(self) -> str:
        return (
            f"<AgentExecutionToolCall id={self.id!s} execution_id={self.execution_id!s} "
            f"seq={self.sequence_number} tool_name={self.tool_name!r} status={self.status!r}>"
        )
