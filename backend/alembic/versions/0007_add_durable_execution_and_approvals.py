"""Add durable execution queue, approvals, LangGraph checkpoints, and approval nodes.

Revision ID: 0007_add_durable_execution_and_approvals
Revises: 0006_add_rag_and_memory
Create Date: 2026-12-25 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007_add_durable_execution_and_approvals"
down_revision: str | Sequence[str] | None = "0006_add_rag_and_memory"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_NODE_TYPES = "'start', 'agent', 'end'"
_NEW_NODE_TYPES = "'start', 'agent', 'approval', 'end'"
_OLD_EXEC_STATUSES = "'pending', 'running', 'succeeded', 'failed', 'cancelled'"
_NEW_EXEC_STATUSES = (
    "'pending', 'queued', 'running', 'awaiting_approval', "
    "'cancel_requested', 'succeeded', 'failed', 'cancelled'"
)
_OLD_STEP_STATUSES = "'running', 'succeeded', 'failed'"
_NEW_STEP_STATUSES = "'running', 'awaiting_approval', 'succeeded', 'failed', 'cancelled'"


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    # 1. Expand workflow_nodes.node_type to include 'approval'.
    if is_sqlite:
        with op.batch_alter_table("workflow_nodes", schema=None) as batch_op:
            batch_op.drop_constraint("type_valid", type_="check")
            batch_op.create_check_constraint(
                "type_valid",
                f"node_type IN ({_NEW_NODE_TYPES})",
            )
    else:
        op.drop_constraint(op.f("ck_workflow_nodes_type_valid"), "workflow_nodes", type_="check")
        op.create_check_constraint(
            op.f("ck_workflow_nodes_type_valid"),
            "workflow_nodes",
            f"node_type IN ({_NEW_NODE_TYPES})",
        )

    # 2. Extend workflow_executions with durable execution fields and statuses.
    if is_sqlite:
        with op.batch_alter_table("workflow_executions", schema=None) as batch_op:
            batch_op.alter_column(
                "status",
                existing_type=sa.String(length=20),
                type_=sa.String(length=24),
                existing_nullable=False,
            )
            batch_op.add_column(
                sa.Column("checkpoint_thread_id", sa.String(length=128), nullable=True)
            )
            batch_op.add_column(sa.Column("idempotency_key", sa.String(length=128), nullable=True))
            batch_op.add_column(
                sa.Column(
                    "attempt_count",
                    sa.Integer(),
                    server_default=sa.text("0"),
                    nullable=False,
                )
            )
            batch_op.add_column(
                sa.Column(
                    "max_attempts",
                    sa.Integer(),
                    server_default=sa.text("3"),
                    nullable=False,
                )
            )
            batch_op.add_column(
                sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True)
            )
            batch_op.add_column(sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True))
            batch_op.add_column(
                sa.Column(
                    "updated_at",
                    sa.DateTime(timezone=True),
                    server_default=sa.func.now(),
                    nullable=False,
                )
            )
            batch_op.drop_constraint("status_valid", type_="check")
            batch_op.create_check_constraint(
                "status_valid",
                f"status IN ({_NEW_EXEC_STATUSES})",
            )
            batch_op.create_check_constraint(
                "attempt_count_nn",
                "attempt_count >= 0",
            )
            batch_op.create_check_constraint(
                "max_attempts_pos",
                "max_attempts >= 1",
            )
    else:
        op.alter_column(
            "workflow_executions",
            "status",
            existing_type=sa.String(length=20),
            type_=sa.String(length=24),
            existing_nullable=False,
        )
        op.add_column(
            "workflow_executions",
            sa.Column("checkpoint_thread_id", sa.String(length=128), nullable=True),
        )
        op.add_column(
            "workflow_executions",
            sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        )
        op.add_column(
            "workflow_executions",
            sa.Column(
                "attempt_count",
                sa.Integer(),
                server_default=sa.text("0"),
                nullable=False,
            ),
        )
        op.add_column(
            "workflow_executions",
            sa.Column(
                "max_attempts",
                sa.Integer(),
                server_default=sa.text("3"),
                nullable=False,
            ),
        )
        op.add_column(
            "workflow_executions",
            sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.add_column(
            "workflow_executions",
            sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.add_column(
            "workflow_executions",
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
        )
        op.drop_constraint(
            op.f("ck_workflow_executions_status_valid"), "workflow_executions", type_="check"
        )
        op.create_check_constraint(
            op.f("ck_workflow_executions_status_valid"),
            "workflow_executions",
            f"status IN ({_NEW_EXEC_STATUSES})",
        )
        op.create_check_constraint(
            op.f("ck_workflow_executions_attempt_count_nn"),
            "workflow_executions",
            "attempt_count >= 0",
        )
        op.create_check_constraint(
            op.f("ck_workflow_executions_max_attempts_pos"),
            "workflow_executions",
            "max_attempts >= 1",
        )

    op.create_index(
        op.f("ix_workflow_executions_checkpoint_thread_id"),
        "workflow_executions",
        ["checkpoint_thread_id"],
        unique=True,
    )
    op.create_index(
        "uq_wf_executions_idempotency",
        "workflow_executions",
        ["owner_id", "workflow_id", "idempotency_key"],
        unique=True,
    )

    # 3. Expand workflow_steps.status to include 'awaiting_approval' and 'cancelled'.
    if is_sqlite:
        with op.batch_alter_table("workflow_steps", schema=None) as batch_op:
            batch_op.drop_constraint("status_valid", type_="check")
            batch_op.create_check_constraint(
                "status_valid",
                f"status IN ({_NEW_STEP_STATUSES})",
            )
    else:
        op.drop_constraint(op.f("ck_workflow_steps_status_valid"), "workflow_steps", type_="check")
        op.create_check_constraint(
            op.f("ck_workflow_steps_status_valid"),
            "workflow_steps",
            f"status IN ({_NEW_STEP_STATUSES})",
        )

    # 4. Create durable database-backed execution job queue.
    op.create_table(
        "workflow_execution_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workflow_execution_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("job_type", sa.String(length=24), nullable=False),
        sa.Column("resume_payload_json", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("priority", sa.Integer(), server_default=sa.text("0"), nullable=False),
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
            "job_type IN ('start', 'resume')",
            name=op.f("ck_workflow_execution_jobs_job_type_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'claimed', 'running', 'completed', 'failed', 'cancelled')",
            name=op.f("ck_workflow_execution_jobs_status_valid"),
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name=op.f("ck_workflow_execution_jobs_attempt_count_nn"),
        ),
        sa.CheckConstraint(
            "max_attempts >= 1",
            name=op.f("ck_workflow_execution_jobs_max_attempts_pos"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_workflow_execution_jobs_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_execution_id"],
            ["workflow_executions.id"],
            name=op.f("fk_workflow_execution_jobs_workflow_execution_id_workflow_executions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_execution_jobs")),
    )
    op.create_index(
        op.f("ix_workflow_execution_jobs_workflow_execution_id"),
        "workflow_execution_jobs",
        ["workflow_execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_execution_jobs_owner_id"),
        "workflow_execution_jobs",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        "ix_wf_jobs_status_available",
        "workflow_execution_jobs",
        ["status", "available_at"],
        unique=False,
    )
    op.create_index(
        "ix_wf_jobs_status_lease",
        "workflow_execution_jobs",
        ["status", "lease_expires_at"],
        unique=False,
    )

    # 5. Create HITL workflow execution approvals table.
    op.create_table(
        "workflow_execution_approvals",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workflow_execution_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workflow_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("node_key", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("context_json", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("decision", sa.String(length=24), nullable=True),
        sa.Column("decision_comment", sa.Text(), nullable=True),
        sa.Column("reviewer_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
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
            "status IN ('pending', 'approved', 'rejected', 'expired', 'cancelled')",
            name=op.f("ck_workflow_execution_approvals_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_workflow_execution_approvals_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
            name=op.f("fk_workflow_execution_approvals_reviewer_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_execution_id"],
            ["workflow_executions.id"],
            name=op.f("fk_workflow_execution_approvals_workflow_execution_id_workflow_executions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_id"],
            ["workflows.id"],
            name=op.f("fk_workflow_execution_approvals_workflow_id_workflows"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_execution_approvals")),
        sa.UniqueConstraint(
            "workflow_execution_id",
            "node_key",
            name="uq_wf_approvals_exec_node",
        ),
    )
    op.create_index(
        op.f("ix_workflow_execution_approvals_workflow_execution_id"),
        "workflow_execution_approvals",
        ["workflow_execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_execution_approvals_workflow_id"),
        "workflow_execution_approvals",
        ["workflow_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_execution_approvals_owner_id"),
        "workflow_execution_approvals",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        "ix_wf_approvals_owner_status_created",
        "workflow_execution_approvals",
        ["owner_id", "status", "created_at"],
        unique=False,
    )

    # 6. Create persistent LangGraph checkpoint tables.
    op.create_table(
        "langgraph_checkpoints",
        sa.Column("thread_id", sa.String(length=128), nullable=False),
        sa.Column("checkpoint_ns", sa.String(length=128), nullable=False),
        sa.Column("checkpoint_id", sa.String(length=128), nullable=False),
        sa.Column("parent_checkpoint_id", sa.String(length=128), nullable=True),
        sa.Column("type", sa.String(length=64), nullable=False),
        sa.Column("checkpoint_blob", sa.LargeBinary(), nullable=False),
        sa.Column("metadata_blob", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "thread_id",
            "checkpoint_ns",
            "checkpoint_id",
            name=op.f("pk_langgraph_checkpoints"),
        ),
    )
    op.create_index(
        "ix_lg_checkpoints_thread_ns",
        "langgraph_checkpoints",
        ["thread_id", "checkpoint_ns"],
        unique=False,
    )

    op.create_table(
        "langgraph_checkpoint_writes",
        sa.Column("thread_id", sa.String(length=128), nullable=False),
        sa.Column("checkpoint_ns", sa.String(length=128), nullable=False),
        sa.Column("checkpoint_id", sa.String(length=128), nullable=False),
        sa.Column("task_id", sa.String(length=128), nullable=False),
        sa.Column("idx", sa.Integer(), nullable=False),
        sa.Column("channel", sa.String(length=256), nullable=False),
        sa.Column("type", sa.String(length=64), nullable=False),
        sa.Column("value_blob", sa.LargeBinary(), nullable=False),
        sa.Column("task_path", sa.String(length=256), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "thread_id",
            "checkpoint_ns",
            "checkpoint_id",
            "task_id",
            "idx",
            name=op.f("pk_langgraph_checkpoint_writes"),
        ),
    )
    op.create_index(
        "ix_lg_cp_writes_lookup",
        "langgraph_checkpoint_writes",
        ["thread_id", "checkpoint_ns", "checkpoint_id"],
        unique=False,
    )


def _ensure_downgrade_data_compatible(bind: sa.Connection) -> None:
    """Abort downgrade before DDL changes if rows use values unsupported in revision 0006."""
    checks = (
        ("workflow_nodes", "node_type", _OLD_NODE_TYPES),
        ("workflow_executions", "status", _OLD_EXEC_STATUSES),
        ("workflow_steps", "status", _OLD_STEP_STATUSES),
    )
    incompatibilities: list[str] = []
    for table_name, column_name, allowed_sql in checks:
        rows = bind.execute(
            sa.text(
                f"SELECT {column_name}, COUNT(*) "
                f"FROM {table_name} "
                f"WHERE {column_name} NOT IN ({allowed_sql}) "
                f"GROUP BY {column_name} "
                f"ORDER BY {column_name}"
            )
        ).all()
        if rows:
            summary = ", ".join(f"{val!r}={count}" for val, count in rows)
            incompatibilities.append(f"{table_name}.{column_name}: {summary}")

    if incompatibilities:
        details = "; ".join(incompatibilities)
        raise RuntimeError(
            "Cannot safely downgrade from 0007_add_durable_execution_and_approvals to "
            "0006_add_rag_and_memory because existing rows contain values unsupported by "
            f"the 0006 schema ({details}). No data was deleted or modified and no schema "
            "changes were applied. Resolve, archive, or migrate these rows explicitly "
            "before downgrading."
        )


def downgrade() -> None:
    bind = op.get_bind()
    _ensure_downgrade_data_compatible(bind)
    is_sqlite = bind.dialect.name == "sqlite"

    op.drop_index("ix_lg_cp_writes_lookup", table_name="langgraph_checkpoint_writes")
    op.drop_table("langgraph_checkpoint_writes")
    op.drop_index("ix_lg_checkpoints_thread_ns", table_name="langgraph_checkpoints")
    op.drop_table("langgraph_checkpoints")

    op.drop_index("ix_wf_approvals_owner_status_created", table_name="workflow_execution_approvals")
    op.drop_index(
        op.f("ix_workflow_execution_approvals_owner_id"),
        table_name="workflow_execution_approvals",
    )
    op.drop_index(
        op.f("ix_workflow_execution_approvals_workflow_id"),
        table_name="workflow_execution_approvals",
    )
    op.drop_index(
        op.f("ix_workflow_execution_approvals_workflow_execution_id"),
        table_name="workflow_execution_approvals",
    )
    op.drop_table("workflow_execution_approvals")

    op.drop_index("ix_wf_jobs_status_lease", table_name="workflow_execution_jobs")
    op.drop_index("ix_wf_jobs_status_available", table_name="workflow_execution_jobs")
    op.drop_index(op.f("ix_workflow_execution_jobs_owner_id"), table_name="workflow_execution_jobs")
    op.drop_index(
        op.f("ix_workflow_execution_jobs_workflow_execution_id"),
        table_name="workflow_execution_jobs",
    )
    op.drop_table("workflow_execution_jobs")

    if is_sqlite:
        with op.batch_alter_table("workflow_steps", schema=None) as batch_op:
            batch_op.drop_constraint("status_valid", type_="check")
            batch_op.create_check_constraint(
                "status_valid",
                f"status IN ({_OLD_STEP_STATUSES})",
            )
    else:
        op.drop_constraint(op.f("ck_workflow_steps_status_valid"), "workflow_steps", type_="check")
        op.create_check_constraint(
            op.f("ck_workflow_steps_status_valid"),
            "workflow_steps",
            f"status IN ({_OLD_STEP_STATUSES})",
        )

    op.drop_index("uq_wf_executions_idempotency", table_name="workflow_executions")
    op.drop_index(
        op.f("ix_workflow_executions_checkpoint_thread_id"),
        table_name="workflow_executions",
    )

    if is_sqlite:
        with op.batch_alter_table("workflow_executions", schema=None) as batch_op:
            batch_op.drop_constraint("max_attempts_pos", type_="check")
            batch_op.drop_constraint("attempt_count_nn", type_="check")
            batch_op.drop_constraint("status_valid", type_="check")
            batch_op.create_check_constraint(
                "status_valid",
                f"status IN ({_OLD_EXEC_STATUSES})",
            )
            batch_op.drop_column("updated_at")
            batch_op.drop_column("paused_at")
            batch_op.drop_column("cancel_requested_at")
            batch_op.drop_column("max_attempts")
            batch_op.drop_column("attempt_count")
            batch_op.drop_column("idempotency_key")
            batch_op.drop_column("checkpoint_thread_id")
            batch_op.alter_column(
                "status",
                existing_type=sa.String(length=24),
                type_=sa.String(length=20),
                existing_nullable=False,
            )
    else:
        op.drop_constraint(
            op.f("ck_workflow_executions_max_attempts_pos"), "workflow_executions", type_="check"
        )
        op.drop_constraint(
            op.f("ck_workflow_executions_attempt_count_nn"), "workflow_executions", type_="check"
        )
        op.drop_constraint(
            op.f("ck_workflow_executions_status_valid"), "workflow_executions", type_="check"
        )
        op.create_check_constraint(
            op.f("ck_workflow_executions_status_valid"),
            "workflow_executions",
            f"status IN ({_OLD_EXEC_STATUSES})",
        )
        op.drop_column("workflow_executions", "updated_at")
        op.drop_column("workflow_executions", "paused_at")
        op.drop_column("workflow_executions", "cancel_requested_at")
        op.drop_column("workflow_executions", "max_attempts")
        op.drop_column("workflow_executions", "attempt_count")
        op.drop_column("workflow_executions", "idempotency_key")
        op.drop_column("workflow_executions", "checkpoint_thread_id")
        op.alter_column(
            "workflow_executions",
            "status",
            existing_type=sa.String(length=24),
            type_=sa.String(length=20),
            existing_nullable=False,
        )

    if is_sqlite:
        with op.batch_alter_table("workflow_nodes", schema=None) as batch_op:
            batch_op.drop_constraint("type_valid", type_="check")
            batch_op.create_check_constraint(
                "type_valid",
                f"node_type IN ({_OLD_NODE_TYPES})",
            )
    else:
        op.drop_constraint(op.f("ck_workflow_nodes_type_valid"), "workflow_nodes", type_="check")
        op.create_check_constraint(
            op.f("ck_workflow_nodes_type_valid"),
            "workflow_nodes",
            f"node_type IN ({_OLD_NODE_TYPES})",
        )
