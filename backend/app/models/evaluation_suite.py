"""Evaluation suite ORM model storing reusable evaluator and judge configuration."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.providers import get_supported_provider_ids
from app.db.base import Base

if TYPE_CHECKING:
    from app.models.evaluation_run import EvaluationRun

MAX_JUDGE_MAX_TOKENS = 8192
_PROVIDER_SQL_VALUES = ", ".join(f"'{p}'" for p in get_supported_provider_ids())


def _utc_now() -> datetime:
    return datetime.now(UTC)


class EvaluationSuite(Base):
    """Owner-scoped reusable evaluation criteria, thresholds, and optional judge config."""

    __tablename__ = "evaluation_suites"
    __table_args__ = (
        UniqueConstraint("id", "owner_id", name="uq_eval_suites_id_owner"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            f"judge_provider IS NULL OR judge_provider IN ({_PROVIDER_SQL_VALUES})",
            name="judge_provider_valid",
        ),
        CheckConstraint(
            "judge_temperature IS NULL OR (judge_temperature >= 0.0 AND judge_temperature <= 2.0)",
            name="judge_temp_range",
        ),
        CheckConstraint(
            f"judge_max_tokens IS NULL OR (judge_max_tokens >= 1 "
            f"AND judge_max_tokens <= {MAX_JUDGE_MAX_TOKENS})",
            name="judge_max_tokens_range",
        ),
        CheckConstraint(
            "(judge_provider IS NULL AND judge_model IS NULL) OR "
            "(judge_provider IS NOT NULL AND judge_model IS NOT NULL "
            "AND length(trim(judge_model)) > 0)",
            name="judge_config_paired",
        ),
        Index("ix_eval_suites_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    evaluators_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    thresholds_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    judge_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    judge_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    judge_temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    judge_max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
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

    runs: Mapped[list[EvaluationRun]] = relationship(
        back_populates="suite",
        foreign_keys="[EvaluationRun.suite_id]",
        viewonly=True,
    )

    def __repr__(self) -> str:
        return (
            f"<EvaluationSuite id={self.id!s} owner_id={self.owner_id!s} "
            f"version={self.version} judge_provider={self.judge_provider!r}>"
        )
