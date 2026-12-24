"""Persistent agent memory ORM model."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.document_chunk import EMBEDDING_VECTOR_TYPE

if TYPE_CHECKING:
    from app.models.agent import Agent

MemoryType = Literal["preference", "project_context", "instruction", "fact", "other"]
MEMORY_TYPES: tuple[str, ...] = ("preference", "project_context", "instruction", "fact", "other")
_MEMORY_TYPE_SQL = ", ".join(f"'{t}'" for t in MEMORY_TYPES)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AgentMemory(Base):
    """Explicitly stored persistent memory scoped strictly to (owner_id, agent_id)."""

    __tablename__ = "agent_memories"
    __table_args__ = (
        CheckConstraint(f"memory_type IN ({_MEMORY_TYPE_SQL})", name="type_valid"),
        CheckConstraint("length(trim(content)) > 0", name="content_not_empty"),
        Index(
            "ix_agent_memories_owner_agent_active",
            "owner_id",
            "agent_id",
            "is_active",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    memory_type: Mapped[str] = mapped_column(String(32), nullable=False, default="fact")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(EMBEDDING_VECTOR_TYPE, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    embedding_dimensions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
        nullable=False,
    )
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

    agent: Mapped[Agent] = relationship(back_populates="memories")

    def __repr__(self) -> str:
        return (
            f"<AgentMemory id={self.id!s} agent_id={self.agent_id!s} "
            f"type={self.memory_type!r} is_active={self.is_active}>"
        )
