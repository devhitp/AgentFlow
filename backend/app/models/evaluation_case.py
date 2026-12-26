"""Evaluation test case ORM model."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.evaluation_dataset import EvaluationDataset


def _utc_now() -> datetime:
    return datetime.now(UTC)


class EvaluationCase(Base):
    """Single owner-scoped benchmark test case within an EvaluationDataset."""

    __tablename__ = "evaluation_cases"
    __table_args__ = (
        UniqueConstraint("id", "owner_id", name="uq_eval_cases_id_owner"),
        UniqueConstraint("dataset_id", "case_key", name="uq_eval_cases_dataset_key"),
        ForeignKeyConstraint(
            ["dataset_id", "owner_id"],
            ["evaluation_datasets.id", "evaluation_datasets.owner_id"],
            name="fk_eval_cases_dataset_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint("length(trim(case_key)) > 0", name="case_key_not_empty"),
        CheckConstraint("length(trim(input_message)) > 0", name="input_not_empty"),
        CheckConstraint("sequence_number >= 1", name="seq_positive"),
        Index("ix_eval_cases_dataset_seq", "dataset_id", "sequence_number"),
        Index("ix_eval_cases_owner_dataset", "owner_id", "dataset_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    case_key: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    input_message: Mapped[str] = mapped_column(Text, nullable=False)
    expected_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected_tools_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    expected_tool_args_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    expected_workflow_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reference_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
        nullable=False,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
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

    dataset: Mapped[EvaluationDataset] = relationship(
        back_populates="cases",
        foreign_keys=[dataset_id],
        overlaps="owner_id",
    )

    def __repr__(self) -> str:
        return (
            f"<EvaluationCase id={self.id!s} dataset_id={self.dataset_id!s} "
            f"case_key={self.case_key!r} seq={self.sequence_number}>"
        )
