"""Agent ORM model."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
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

from app.core.providers import get_supported_provider_ids
from app.db.base import Base

if TYPE_CHECKING:
    from app.models.agent_knowledge_binding import AgentKnowledgeBinding
    from app.models.agent_memory import AgentMemory
    from app.models.execution import AgentExecution
    from app.models.tool_binding import AgentToolBinding
    from app.models.user import User

MAX_AGENT_NAME_LENGTH = 120
MAX_PROVIDER_LENGTH = 32
MAX_MODEL_NAME_LENGTH = 120
MIN_TEMPERATURE = 0.0
MAX_TEMPERATURE = 2.0
MIN_MAX_TOKENS = 1
MAX_MAX_TOKENS = 32768

_PROVIDER_SQL_VALUES = ", ".join(f"'{p}'" for p in get_supported_provider_ids())


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Agent(Base):
    """User-owned AI agent configuration (no credentials or API keys stored)."""

    __tablename__ = "agents"
    __table_args__ = (
        CheckConstraint(
            f"temperature >= {MIN_TEMPERATURE} AND temperature <= {MAX_TEMPERATURE}",
            name="temperature_range",
        ),
        CheckConstraint(
            f"max_tokens >= {MIN_MAX_TOKENS} AND max_tokens <= {MAX_MAX_TOKENS}",
            name="max_tokens_range",
        ),
        CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),
        CheckConstraint("length(trim(system_prompt)) > 0", name="system_prompt_not_empty"),
        CheckConstraint("length(trim(model_name)) > 0", name="model_name_not_empty"),
        CheckConstraint(f"provider IN ({_PROVIDER_SQL_VALUES})", name="provider_supported"),
        Index("uq_agents_id_owner", "id", "owner_id", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(MAX_AGENT_NAME_LENGTH), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(
        String(MAX_PROVIDER_LENGTH),
        nullable=False,
        default="ollama",
    )
    model_name: Mapped[str] = mapped_column(String(MAX_MODEL_NAME_LENGTH), nullable=False)
    temperature: Mapped[float] = mapped_column(Float, nullable=False, default=0.7)
    max_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=2048)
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

    owner: Mapped[User] = relationship(back_populates="agents")
    executions: Mapped[list[AgentExecution]] = relationship(
        back_populates="agent",
        cascade="all, delete-orphan",
    )
    tool_bindings: Mapped[list[AgentToolBinding]] = relationship(
        back_populates="agent",
        cascade="all, delete-orphan",
    )
    knowledge_bindings: Mapped[list[AgentKnowledgeBinding]] = relationship(
        back_populates="agent",
        cascade="all, delete-orphan",
    )
    memories: Mapped[list[AgentMemory]] = relationship(
        back_populates="agent",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return (
            f"<Agent id={self.id!s} owner_id={self.owner_id!s} "
            f"provider={self.provider!r} is_active={self.is_active}>"
        )
