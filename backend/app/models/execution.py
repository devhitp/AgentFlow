"""Agent execution history ORM model."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

from sqlalchemy import (
    JSON,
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
    from app.models.agent import Agent
    from app.models.tool_call import AgentExecutionToolCall

ExecutionStatus = Literal["pending", "running", "succeeded", "failed"]
EXECUTION_STATUSES: tuple[str, ...] = ("pending", "running", "succeeded", "failed")
_STATUS_SQL_VALUES = ", ".join(f"'{s}'" for s in EXECUTION_STATUSES)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AgentExecution(Base):
    """Persisted record of a single agent execution attempt."""

    __tablename__ = "agent_executions"
    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUS_SQL_VALUES})", name="status_valid"),
        CheckConstraint("length(trim(input_message)) > 0", name="input_message_not_empty"),
        CheckConstraint("prompt_tokens IS NULL OR prompt_tokens >= 0", name="prompt_tokens_nn"),
        CheckConstraint(
            "completion_tokens IS NULL OR completion_tokens >= 0",
            name="completion_tokens_nn",
        ),
        CheckConstraint(
            "total_duration_ms IS NULL OR total_duration_ms >= 0",
            name="total_duration_ms_nn",
        ),
        Index(
            "ix_agent_executions_owner_agent_created",
            "owner_id",
            "agent_id",
            "created_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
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
    input_message: Mapped[str] = mapped_column(Text, nullable=False)
    output_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retrieval_metadata_json: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utc_now,
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    agent: Mapped[Agent] = relationship(back_populates="executions")
    tool_calls: Mapped[list[AgentExecutionToolCall]] = relationship(
        back_populates="execution",
        cascade="all, delete-orphan",
        order_by="AgentExecutionToolCall.sequence_number",
    )

    def __repr__(self) -> str:
        return (
            f"<AgentExecution id={self.id!s} agent_id={self.agent_id!s} "
            f"owner_id={self.owner_id!s} status={self.status!r}>"
        )
