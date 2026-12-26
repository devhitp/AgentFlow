"""Add evaluation datasets, cases, suites, runs, case results, and jobs tables.

Revision ID: 0009_add_evaluation_and_benchmarking
Revises: 0008_add_observability_tables
Create Date: 2026-12-25 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009_add_evaluation_and_benchmarking"
down_revision: str | Sequence[str] | None = "0008_add_observability_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DATASET_TARGET_TYPES_SQL = "'agent', 'workflow', 'both'"
_RUN_TARGET_TYPES_SQL = "'agent', 'workflow'"
_RUN_STATUSES_SQL = "'queued', 'running', 'succeeded', 'failed', 'partial', 'cancelled'"
_CASE_RESULT_STATUSES_SQL = (
    "'pending', 'running', 'passed', 'failed', 'error', 'interrupted_approval', 'cancelled'"
)
_JOB_STATUSES_SQL = "'queued', 'claimed', 'running', 'completed', 'failed', 'cancelled'"


def _nullable_composite_fk(
    *,
    is_postgres: bool,
    table_name: str,
    local_col: str,
    ref_table: str,
    constraint_name: str,
) -> sa.ForeignKeyConstraint | None:
    """Create a composite (local_col, owner_id) FK.

    On PostgreSQL (15+), column-list ``ON DELETE SET NULL (local_col)`` keeps
    ``owner_id NOT NULL`` and allows user cascade deletes without ordering errors.
    On SQLite (which lacks column-list SET NULL syntax), omit ``ondelete`` here
    and enforce detachment in the service layer.
    """
    if is_postgres:
        return None
    return sa.ForeignKeyConstraint(
        [local_col, "owner_id"],
        [f"{ref_table}.id", f"{ref_table}.owner_id"],
        name=op.f(constraint_name),
    )


def _add_pg_nullable_composite_fk(
    *,
    table_name: str,
    local_col: str,
    ref_table: str,
    constraint_name: str,
) -> None:
    op.execute(
        f"ALTER TABLE {table_name} "
        f"ADD CONSTRAINT {constraint_name} "
        f"FOREIGN KEY ({local_col}, owner_id) "
        f"REFERENCES {ref_table} (id, owner_id) "
        f"ON DELETE SET NULL ({local_col})"
    )


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    # 1. evaluation_datasets
    op.create_table(
        "evaluation_datasets",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("target_type", sa.String(length=16), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("tags_json", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(name)) > 0",
            name=op.f("ck_evaluation_datasets_name_not_empty"),
        ),
        sa.CheckConstraint(
            f"target_type IN ({_DATASET_TARGET_TYPES_SQL})",
            name=op.f("ck_evaluation_datasets_target_type_valid"),
        ),
        sa.CheckConstraint(
            "version >= 1",
            name=op.f("ck_evaluation_datasets_version_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_evaluation_datasets_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluation_datasets")),
        sa.UniqueConstraint("id", "owner_id", name="uq_eval_datasets_id_owner"),
    )
    op.create_index(
        op.f("ix_evaluation_datasets_owner_id"),
        "evaluation_datasets",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        "ix_eval_datasets_owner_created",
        "evaluation_datasets",
        ["owner_id", "created_at"],
        unique=False,
    )

    # 2. evaluation_cases
    op.create_table(
        "evaluation_cases",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("dataset_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("case_key", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=True),
        sa.Column("input_message", sa.Text(), nullable=False),
        sa.Column("expected_output", sa.Text(), nullable=True),
        sa.Column("expected_tools_json", sa.JSON(), nullable=True),
        sa.Column("expected_tool_args_json", sa.JSON(), nullable=True),
        sa.Column("expected_workflow_status", sa.String(length=32), nullable=True),
        sa.Column("reference_context", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("sequence_number", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(case_key)) > 0",
            name=op.f("ck_evaluation_cases_case_key_not_empty"),
        ),
        sa.CheckConstraint(
            "length(trim(input_message)) > 0",
            name=op.f("ck_evaluation_cases_input_not_empty"),
        ),
        sa.CheckConstraint(
            "sequence_number >= 1",
            name=op.f("ck_evaluation_cases_seq_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id", "owner_id"],
            ["evaluation_datasets.id", "evaluation_datasets.owner_id"],
            name=op.f("fk_eval_cases_dataset_owner"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_evaluation_cases_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluation_cases")),
        sa.UniqueConstraint("id", "owner_id", name="uq_eval_cases_id_owner"),
        sa.UniqueConstraint("dataset_id", "case_key", name="uq_eval_cases_dataset_key"),
    )
    op.create_index(
        op.f("ix_evaluation_cases_dataset_id"),
        "evaluation_cases",
        ["dataset_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evaluation_cases_owner_id"),
        "evaluation_cases",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        "ix_eval_cases_dataset_seq",
        "evaluation_cases",
        ["dataset_id", "sequence_number"],
        unique=False,
    )
    op.create_index(
        "ix_eval_cases_owner_dataset",
        "evaluation_cases",
        ["owner_id", "dataset_id"],
        unique=False,
    )

    # 3. evaluation_suites
    op.create_table(
        "evaluation_suites",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("evaluators_json", sa.JSON(), nullable=False),
        sa.Column("thresholds_json", sa.JSON(), nullable=True),
        sa.Column("judge_provider", sa.String(length=32), nullable=True),
        sa.Column("judge_model", sa.String(length=120), nullable=True),
        sa.Column("judge_temperature", sa.Float(), nullable=True),
        sa.Column("judge_max_tokens", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(name)) > 0",
            name=op.f("ck_evaluation_suites_name_not_empty"),
        ),
        sa.CheckConstraint(
            "version >= 1",
            name=op.f("ck_evaluation_suites_version_positive"),
        ),
        sa.CheckConstraint(
            "judge_provider IS NULL OR judge_provider IN ('ollama')",
            name=op.f("ck_evaluation_suites_judge_provider_valid"),
        ),
        sa.CheckConstraint(
            "judge_temperature IS NULL OR (judge_temperature >= 0.0 AND judge_temperature <= 2.0)",
            name=op.f("ck_evaluation_suites_judge_temp_range"),
        ),
        sa.CheckConstraint(
            "judge_max_tokens IS NULL OR (judge_max_tokens >= 1 AND judge_max_tokens <= 8192)",
            name=op.f("ck_evaluation_suites_judge_max_tokens_range"),
        ),
        sa.CheckConstraint(
            "(judge_provider IS NULL AND judge_model IS NULL) OR "
            "(judge_provider IS NOT NULL AND judge_model IS NOT NULL "
            "AND length(trim(judge_model)) > 0)",
            name=op.f("ck_evaluation_suites_judge_config_paired"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_evaluation_suites_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluation_suites")),
        sa.UniqueConstraint("id", "owner_id", name="uq_eval_suites_id_owner"),
    )
    op.create_index(
        op.f("ix_evaluation_suites_owner_id"),
        "evaluation_suites",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        "ix_eval_suites_owner_created",
        "evaluation_suites",
        ["owner_id", "created_at"],
        unique=False,
    )

    # 4. evaluation_runs
    run_extra_constraints: list[sa.Constraint] = []
    for col, ref, cname in (
        ("dataset_id", "evaluation_datasets", "fk_eval_runs_dataset_owner"),
        ("suite_id", "evaluation_suites", "fk_eval_runs_suite_owner"),
    ):
        fk = _nullable_composite_fk(
            is_postgres=is_postgres,
            table_name="evaluation_runs",
            local_col=col,
            ref_table=ref,
            constraint_name=cname,
        )
        if fk is not None:
            run_extra_constraints.append(fk)

    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("dataset_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("suite_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("target_type", sa.String(length=16), nullable=False),
        sa.Column("target_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column("config_snapshot_json", sa.JSON(), nullable=False),
        sa.Column("data_snapshot_json", sa.JSON(), nullable=False),
        sa.Column("snapshot_meta_json", sa.JSON(), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("data_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("total_cases", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("completed_cases", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("passed_cases", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("failed_cases", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error_cases", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("summary_metrics_json", sa.JSON(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        *run_extra_constraints,
        sa.CheckConstraint(
            f"target_type IN ({_RUN_TARGET_TYPES_SQL})",
            name=op.f("ck_evaluation_runs_target_type_valid"),
        ),
        sa.CheckConstraint(
            f"status IN ({_RUN_STATUSES_SQL})",
            name=op.f("ck_evaluation_runs_status_valid"),
        ),
        sa.CheckConstraint(
            "total_cases >= 0",
            name=op.f("ck_evaluation_runs_total_cases_nn"),
        ),
        sa.CheckConstraint(
            "completed_cases >= 0",
            name=op.f("ck_evaluation_runs_completed_cases_nn"),
        ),
        sa.CheckConstraint(
            "passed_cases >= 0",
            name=op.f("ck_evaluation_runs_passed_cases_nn"),
        ),
        sa.CheckConstraint(
            "failed_cases >= 0",
            name=op.f("ck_evaluation_runs_failed_cases_nn"),
        ),
        sa.CheckConstraint(
            "error_cases >= 0",
            name=op.f("ck_evaluation_runs_error_cases_nn"),
        ),
        sa.CheckConstraint(
            "length(config_hash) = 64",
            name=op.f("ck_evaluation_runs_config_hash_len"),
        ),
        sa.CheckConstraint(
            "length(data_hash) = 64",
            name=op.f("ck_evaluation_runs_data_hash_len"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_evaluation_runs_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluation_runs")),
        sa.UniqueConstraint("id", "owner_id", name="uq_eval_runs_id_owner"),
    )
    if is_postgres:
        _add_pg_nullable_composite_fk(
            table_name="evaluation_runs",
            local_col="dataset_id",
            ref_table="evaluation_datasets",
            constraint_name="fk_eval_runs_dataset_owner",
        )
        _add_pg_nullable_composite_fk(
            table_name="evaluation_runs",
            local_col="suite_id",
            ref_table="evaluation_suites",
            constraint_name="fk_eval_runs_suite_owner",
        )

    op.create_index(
        op.f("ix_evaluation_runs_owner_id"),
        "evaluation_runs",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evaluation_runs_dataset_id"),
        "evaluation_runs",
        ["dataset_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evaluation_runs_suite_id"),
        "evaluation_runs",
        ["suite_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evaluation_runs_target_id"),
        "evaluation_runs",
        ["target_id"],
        unique=False,
    )
    op.create_index(
        "uq_eval_runs_owner_idempotency",
        "evaluation_runs",
        ["owner_id", "idempotency_key"],
        unique=True,
    )
    op.create_index(
        "ix_eval_runs_owner_target_created",
        "evaluation_runs",
        ["owner_id", "target_type", "target_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_eval_runs_owner_status_created",
        "evaluation_runs",
        ["owner_id", "status", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_eval_runs_config_hash",
        "evaluation_runs",
        ["owner_id", "config_hash"],
        unique=False,
    )
    op.create_index(
        "ix_eval_runs_data_hash",
        "evaluation_runs",
        ["owner_id", "data_hash"],
        unique=False,
    )

    # 5. evaluation_case_results
    result_extra_constraints: list[sa.Constraint] = []
    case_fk = _nullable_composite_fk(
        is_postgres=is_postgres,
        table_name="evaluation_case_results",
        local_col="case_id",
        ref_table="evaluation_cases",
        constraint_name="fk_eval_case_results_case_owner",
    )
    if case_fk is not None:
        result_extra_constraints.append(case_fk)

    op.create_table(
        "evaluation_case_results",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("case_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("case_key", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("input_message", sa.Text(), nullable=False),
        sa.Column("expected_snapshot_json", sa.JSON(), nullable=True),
        sa.Column("actual_output", sa.Text(), nullable=True),
        sa.Column("actual_model_name", sa.String(length=120), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("tool_calls_json", sa.JSON(), nullable=True),
        sa.Column("retrieval_metadata_json", sa.JSON(), nullable=True),
        sa.Column("evaluator_results_json", sa.JSON(), nullable=True),
        sa.Column("judge_results_json", sa.JSON(), nullable=True),
        sa.Column("overall_score", sa.Float(), nullable=True),
        sa.Column("passed", sa.Boolean(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        *result_extra_constraints,
        sa.CheckConstraint(
            f"status IN ({_CASE_RESULT_STATUSES_SQL})",
            name=op.f("ck_evaluation_case_results_status_valid"),
        ),
        sa.CheckConstraint(
            "overall_score IS NULL OR (overall_score >= 0.0 AND overall_score <= 1.0)",
            name=op.f("ck_evaluation_case_results_overall_score_range"),
        ),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name=op.f("ck_evaluation_case_results_duration_ms_nn"),
        ),
        sa.CheckConstraint(
            "prompt_tokens IS NULL OR prompt_tokens >= 0",
            name=op.f("ck_evaluation_case_results_prompt_tokens_nn"),
        ),
        sa.CheckConstraint(
            "completion_tokens IS NULL OR completion_tokens >= 0",
            name=op.f("ck_evaluation_case_results_completion_tokens_nn"),
        ),
        sa.CheckConstraint(
            "length(trim(case_key)) > 0",
            name=op.f("ck_evaluation_case_results_case_key_not_empty"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_evaluation_case_results_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id", "owner_id"],
            ["evaluation_runs.id", "evaluation_runs.owner_id"],
            name=op.f("fk_eval_case_results_run_owner"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluation_case_results")),
        sa.UniqueConstraint("run_id", "case_key", name="uq_eval_case_results_run_key"),
    )
    if is_postgres:
        _add_pg_nullable_composite_fk(
            table_name="evaluation_case_results",
            local_col="case_id",
            ref_table="evaluation_cases",
            constraint_name="fk_eval_case_results_case_owner",
        )

    op.create_index(
        op.f("ix_evaluation_case_results_run_id"),
        "evaluation_case_results",
        ["run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evaluation_case_results_case_id"),
        "evaluation_case_results",
        ["case_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evaluation_case_results_owner_id"),
        "evaluation_case_results",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        "ix_eval_case_results_run_status",
        "evaluation_case_results",
        ["run_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_eval_case_results_owner_run",
        "evaluation_case_results",
        ["owner_id", "run_id"],
        unique=False,
    )

    # 6. evaluation_jobs
    op.create_table(
        "evaluation_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default=sa.text("3"), nullable=False),
        sa.Column("worker_id", sa.String(length=128), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.Column("last_error_message", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            f"status IN ({_JOB_STATUSES_SQL})",
            name=op.f("ck_evaluation_jobs_status_valid"),
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name=op.f("ck_evaluation_jobs_attempt_count_nn"),
        ),
        sa.CheckConstraint(
            "max_attempts >= 1",
            name=op.f("ck_evaluation_jobs_max_attempts_pos"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_evaluation_jobs_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id", "owner_id"],
            ["evaluation_runs.id", "evaluation_runs.owner_id"],
            name=op.f("fk_eval_jobs_run_owner"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluation_jobs")),
    )
    op.create_index(
        op.f("ix_evaluation_jobs_run_id"),
        "evaluation_jobs",
        ["run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evaluation_jobs_owner_id"),
        "evaluation_jobs",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        "ix_eval_jobs_status_available",
        "evaluation_jobs",
        ["status", "available_at"],
        unique=False,
    )
    op.create_index(
        "ix_eval_jobs_status_lease",
        "evaluation_jobs",
        ["status", "lease_expires_at"],
        unique=False,
    )
    op.create_index(
        "ix_eval_jobs_owner_run",
        "evaluation_jobs",
        ["owner_id", "run_id"],
        unique=False,
    )


def _ensure_downgrade_safe(bind: sa.Connection) -> None:
    """Abort downgrade before dropping tables if persisted evaluation data exists."""
    tables = (
        "evaluation_datasets",
        "evaluation_cases",
        "evaluation_suites",
        "evaluation_runs",
        "evaluation_case_results",
        "evaluation_jobs",
    )
    non_empty: list[str] = []
    for table_name in tables:
        count = int(bind.execute(sa.text(f"SELECT COUNT(*) FROM {table_name}")).scalar_one())
        if count > 0:
            non_empty.append(f"{table_name}={count}")

    if non_empty:
        details = ", ".join(non_empty)
        raise RuntimeError(
            "Cannot safely downgrade from 0009_add_evaluation_and_benchmarking to "
            "0008_add_observability_tables because evaluation tables contain persisted data "
            f"({details}). No data was deleted and no schema changes were applied. "
            "Export or remove evaluation data explicitly before downgrading."
        )


def downgrade() -> None:
    if not op.get_context().as_sql:
        _ensure_downgrade_safe(op.get_bind())

    op.drop_index("ix_eval_jobs_owner_run", table_name="evaluation_jobs")
    op.drop_index("ix_eval_jobs_status_lease", table_name="evaluation_jobs")
    op.drop_index("ix_eval_jobs_status_available", table_name="evaluation_jobs")
    op.drop_index(op.f("ix_evaluation_jobs_owner_id"), table_name="evaluation_jobs")
    op.drop_index(op.f("ix_evaluation_jobs_run_id"), table_name="evaluation_jobs")
    op.drop_table("evaluation_jobs")

    op.drop_index("ix_eval_case_results_owner_run", table_name="evaluation_case_results")
    op.drop_index("ix_eval_case_results_run_status", table_name="evaluation_case_results")
    op.drop_index(
        op.f("ix_evaluation_case_results_owner_id"),
        table_name="evaluation_case_results",
    )
    op.drop_index(
        op.f("ix_evaluation_case_results_case_id"),
        table_name="evaluation_case_results",
    )
    op.drop_index(
        op.f("ix_evaluation_case_results_run_id"),
        table_name="evaluation_case_results",
    )
    op.drop_table("evaluation_case_results")

    op.drop_index("ix_eval_runs_data_hash", table_name="evaluation_runs")
    op.drop_index("ix_eval_runs_config_hash", table_name="evaluation_runs")
    op.drop_index("ix_eval_runs_owner_status_created", table_name="evaluation_runs")
    op.drop_index("ix_eval_runs_owner_target_created", table_name="evaluation_runs")
    op.drop_index("uq_eval_runs_owner_idempotency", table_name="evaluation_runs")
    op.drop_index(op.f("ix_evaluation_runs_target_id"), table_name="evaluation_runs")
    op.drop_index(op.f("ix_evaluation_runs_suite_id"), table_name="evaluation_runs")
    op.drop_index(op.f("ix_evaluation_runs_dataset_id"), table_name="evaluation_runs")
    op.drop_index(op.f("ix_evaluation_runs_owner_id"), table_name="evaluation_runs")
    op.drop_table("evaluation_runs")

    op.drop_index("ix_eval_suites_owner_created", table_name="evaluation_suites")
    op.drop_index(op.f("ix_evaluation_suites_owner_id"), table_name="evaluation_suites")
    op.drop_table("evaluation_suites")

    op.drop_index("ix_eval_cases_owner_dataset", table_name="evaluation_cases")
    op.drop_index("ix_eval_cases_dataset_seq", table_name="evaluation_cases")
    op.drop_index(op.f("ix_evaluation_cases_owner_id"), table_name="evaluation_cases")
    op.drop_index(op.f("ix_evaluation_cases_dataset_id"), table_name="evaluation_cases")
    op.drop_table("evaluation_cases")

    op.drop_index("ix_eval_datasets_owner_created", table_name="evaluation_datasets")
    op.drop_index(op.f("ix_evaluation_datasets_owner_id"), table_name="evaluation_datasets")
    op.drop_table("evaluation_datasets")
