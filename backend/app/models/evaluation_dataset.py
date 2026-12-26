"""Evaluation dataset ORM model."""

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
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.evaluation_case import EvaluationCase
    from app.models.evaluation_run import EvaluationRun

DatasetTargetType = Literal["agent", "workflow", "both"]
DATASET_TARGET_TYPES: tuple[str, ...] = ("agent", "workflow", "both")
_DATASET_TARGET_TYPES_SQL = ", ".join(f"'{t}'" for t in DATASET_TARGET_TYPES)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class EvaluationDataset(Base):
    """Owner-scoped versioned collection of evaluation test cases."""

    __tablename__ = "evaluation_datasets"
    __table_args__ = (
        UniqueConstraint("id", "owner_id", name="uq_eval_datasets_id_owner"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_empty"),
        CheckConstraint(f"target_type IN ({_DATASET_TARGET_TYPES_SQL})", name="target_type_valid"),
        CheckConstraint("version >= 1", name="version_positive"),
        Index("ix_eval_datasets_owner_created", "owner_id", "created_at"),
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
    target_type: Mapped[str] = mapped_column(String(16), nullable=False, default="agent")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    tags_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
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

    cases: Mapped[list[EvaluationCase]] = relationship(
        back_populates="dataset",
        cascade="all, delete-orphan",
        order_by="EvaluationCase.sequence_number",
        foreign_keys="[EvaluationCase.dataset_id]",
    )
    runs: Mapped[list[EvaluationRun]] = relationship(
        back_populates="dataset",
        foreign_keys="[EvaluationRun.dataset_id]",
        viewonly=True,
    )

    def __repr__(self) -> str:
        return (
            f"<EvaluationDataset id={self.id!s} owner_id={self.owner_id!s} "
            f"target_type={self.target_type!r} version={self.version}>"
        )
