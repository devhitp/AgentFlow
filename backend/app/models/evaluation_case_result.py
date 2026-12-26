"""Per-case evaluation result ORM model isolated from normal executions."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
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
    from app.models.evaluation_run import EvaluationRun

EvalCaseResultStatus = Literal[
    "pending",
    "running",
    "passed",
    "failed",
    "error",
    "interrupted_approval",
    "cancelled",
]
EVAL_CASE_RESULT_STATUSES: tuple[str, ...] = (
    "pending",
    "running",
    "passed",
    "failed",
    "error",
    "interrupted_approval",
    "cancelled",
)
_CASE_RESULT_STATUSES_SQL = ", ".join(f"'{s}'" for s in EVAL_CASE_RESULT_STATUSES)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class EvaluationCaseResult(Base):
    """Isolated outcome, tool trace, RAG metadata, and scores for a single benchmark case."""

    __tablename__ = "evaluation_case_results"
    __table_args__ = (
        UniqueConstraint("run_id", "case_key", name="uq_eval_case_results_run_key"),
        ForeignKeyConstraint(
            ["run_id", "owner_id"],
            ["evaluation_runs.id", "evaluation_runs.owner_id"],
            name="fk_eval_case_results_run_owner",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["case_id", "owner_id"],
            ["evaluation_cases.id", "evaluation_cases.owner_id"],
            name="fk_eval_case_results_case_owner",
        ),
        CheckConstraint(f"status IN ({_CASE_RESULT_STATUSES_SQL})", name="status_valid"),
        CheckConstraint(
            "overall_score IS NULL OR (overall_score >= 0.0 AND overall_score <= 1.0)",
            name="overall_score_range",
        ),
        CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="duration_ms_nn"),
        CheckConstraint("prompt_tokens IS NULL OR prompt_tokens >= 0", name="prompt_tokens_nn"),
        CheckConstraint(
            "completion_tokens IS NULL OR completion_tokens >= 0",
            name="completion_tokens_nn",
        ),
        CheckConstraint("length(trim(case_key)) > 0", name="case_key_not_empty"),
        Index("ix_eval_case_results_run_status", "run_id", "status"),
        Index("ix_eval_case_results_owner_run", "owner_id", "run_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=False,
    )
    case_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        index=True,
        nullable=True,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    case_key: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")

    input_message: Mapped[str] = mapped_column(Text, nullable=False)
    expected_snapshot_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    actual_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    actual_model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    tool_calls_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    retrieval_metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    evaluator_results_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    judge_results_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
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

    run: Mapped[EvaluationRun] = relationship(
        back_populates="case_results",
        foreign_keys=[run_id],
        overlaps="owner_id",
    )

    def __repr__(self) -> str:
        return (
            f"<EvaluationCaseResult id={self.id!s} run_id={self.run_id!s} "
            f"case_key={self.case_key!r} status={self.status!r} score={self.overall_score}>"
        )
