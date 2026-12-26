"""Evaluation run ORM model separating config and data snapshots."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.evaluation_case_result import EvaluationCaseResult
    from app.models.evaluation_dataset import EvaluationDataset
    from app.models.evaluation_job import EvaluationJob
    from app.models.evaluation_suite import EvaluationSuite

EvalTargetType = Literal["agent", "workflow"]
EVAL_TARGET_TYPES: tuple[str, ...] = ("agent", "workflow")
_TARGET_TYPES_SQL = ", ".join(f"'{t}'" for t in EVAL_TARGET_TYPES)

EvalRunStatus = Literal["queued", "running", "succeeded", "failed", "partial", "cancelled"]
EVAL_RUN_STATUSES: tuple[str, ...] = (
    "queued",
    "running",
    "succeeded",
    "failed",
    "partial",
    "cancelled",
)
_RUN_STATUSES_SQL = ", ".join(f"'{s}'" for s in EVAL_RUN_STATUSES)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class EvaluationRun(Base):
    """Persisted batch evaluation run with separate immutable config and data snapshots."""

    __tablename__ = "evaluation_runs"
    __table_args__ = (
        UniqueConstraint("id", "owner_id", name="uq_eval_runs_id_owner"),
        ForeignKeyConstraint(
            ["dataset_id", "owner_id"],
            ["evaluation_datasets.id", "evaluation_datasets.owner_id"],
            name="fk_eval_runs_dataset_owner",
        ),
        ForeignKeyConstraint(
            ["suite_id", "owner_id"],
            ["evaluation_suites.id", "evaluation_suites.owner_id"],
            name="fk_eval_runs_suite_owner",
        ),
        CheckConstraint(f"target_type IN ({_TARGET_TYPES_SQL})", name="target_type_valid"),
        CheckConstraint(f"status IN ({_RUN_STATUSES_SQL})", name="status_valid"),
        CheckConstraint("total_cases >= 0", name="total_cases_nn"),
        CheckConstraint("completed_cases >= 0", name="completed_cases_nn"),
        CheckConstraint("passed_cases >= 0", name="passed_cases_nn"),
        CheckConstraint("failed_cases >= 0", name="failed_cases_nn"),
        CheckConstraint("error_cases >= 0", name="error_cases_nn"),
        CheckConstraint("length(config_hash) = 64", name="config_hash_len"),
        CheckConstraint("length(data_hash) = 64", name="data_hash_len"),
        Index(
            "uq_eval_runs_owner_idempotency",
            "owner_id",
            "idempotency_key",
            unique=True,
        ),
        Index(
            "ix_eval_runs_owner_target_created",
            "owner_id",
            "target_type",
            "target_id",
            "created_at",
        ),
        Index(
            "ix_eval_runs_owner_status_created",
            "owner_id",
            "status",
            "created_at",
        ),
        Index("ix_eval_runs_config_hash", "owner_id", "config_hash"),
        Index("ix_eval_runs_data_hash", "owner_id", "data_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    suite_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), index=True, nullable=False)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)

    # Separated immutable snapshots for honest reproducibility guarantees.
    config_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    data_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    snapshot_meta_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    data_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    total_cases: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    completed_cases: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    passed_cases: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    failed_cases: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    error_cases: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    summary_metrics_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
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

    dataset: Mapped[EvaluationDataset | None] = relationship(
        back_populates="runs",
        foreign_keys=[dataset_id],
        viewonly=True,
    )
    suite: Mapped[EvaluationSuite | None] = relationship(
        back_populates="runs",
        foreign_keys=[suite_id],
        viewonly=True,
    )
    case_results: Mapped[list[EvaluationCaseResult]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="EvaluationCaseResult.case_key",
        foreign_keys="[EvaluationCaseResult.run_id]",
    )
    jobs: Mapped[list[EvaluationJob]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        foreign_keys="[EvaluationJob.run_id]",
    )

    def __repr__(self) -> str:
        return (
            f"<EvaluationRun id={self.id!s} owner_id={self.owner_id!s} "
            f"target={self.target_type}:{self.target_id!s} status={self.status!r}>"
        )
