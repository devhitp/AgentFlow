"""Add workflow execution events, worker heartbeats, and users.is_admin.

Revision ID: 0008_add_observability_tables
Revises: 0007_add_durable_execution_and_approvals
Create Date: 2026-12-25 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008_add_observability_tables"
down_revision: str | Sequence[str] | None = "0007_add_durable_execution_and_approvals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVENT_TYPES_SQL = (
    "'execution_queued', 'job_claimed', 'worker_started', 'execution_started', "
    "'node_started', 'node_completed', 'node_failed', 'approval_requested', "
    "'approval_decided', 'execution_resumed', 'retry_scheduled', 'lease_recovered', "
    "'cancellation_requested', 'execution_cancelled', 'execution_succeeded', 'execution_failed'"
)


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    # 1. Explicit admin flag on users for global operations authorization.
    if is_sqlite:
        with op.batch_alter_table("users", schema=None) as batch_op:
            batch_op.add_column(
                sa.Column(
                    "is_admin",
                    sa.Boolean(),
                    server_default=sa.text("0"),
                    nullable=False,
                )
            )
    else:
        op.add_column(
            "users",
            sa.Column(
                "is_admin",
                sa.Boolean(),
                server_default=sa.text("false"),
                nullable=False,
            ),
        )

    # 2. Append-only structured execution tracing events.
    op.create_table(
        "workflow_execution_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("execution_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workflow_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("job_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"event_type IN ({_EVENT_TYPES_SQL})",
            name=op.f("ck_workflow_execution_events_event_type_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["workflow_executions.id"],
            name=op.f("fk_workflow_execution_events_execution_id_workflow_executions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_workflow_execution_events_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_id"],
            ["workflows.id"],
            name=op.f("fk_workflow_execution_events_workflow_id_workflows"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_execution_events")),
    )
    op.create_index(
        op.f("ix_workflow_execution_events_execution_id"),
        "workflow_execution_events",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_execution_events_workflow_id"),
        "workflow_execution_events",
        ["workflow_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_execution_events_owner_id"),
        "workflow_execution_events",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_execution_events_correlation_id"),
        "workflow_execution_events",
        ["correlation_id"],
        unique=False,
    )
    op.create_index(
        "ix_wf_events_exec_created",
        "workflow_execution_events",
        ["execution_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_wf_events_owner_created",
        "workflow_execution_events",
        ["owner_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_wf_events_type_created",
        "workflow_execution_events",
        ["event_type", "created_at"],
        unique=False,
    )

    # 3. Persistent worker heartbeat registry.
    op.create_table(
        "worker_heartbeats",
        sa.Column("worker_id", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("current_job_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("current_execution_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("processed_jobs", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("failed_jobs", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("concurrency", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "last_heartbeat_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('starting', 'idle', 'busy', 'draining', 'stopped')",
            name=op.f("ck_worker_heartbeats_status_valid"),
        ),
        sa.CheckConstraint("processed_jobs >= 0", name=op.f("ck_worker_heartbeats_processed_nn")),
        sa.CheckConstraint("failed_jobs >= 0", name=op.f("ck_worker_heartbeats_failed_nn")),
        sa.CheckConstraint("concurrency >= 1", name=op.f("ck_worker_heartbeats_concurrency_pos")),
        sa.PrimaryKeyConstraint("worker_id", name=op.f("pk_worker_heartbeats")),
    )
    op.create_index(
        "ix_worker_hb_status_last",
        "worker_heartbeats",
        ["status", "last_heartbeat_at"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    op.drop_index("ix_worker_hb_status_last", table_name="worker_heartbeats")
    op.drop_table("worker_heartbeats")

    op.drop_index("ix_wf_events_type_created", table_name="workflow_execution_events")
    op.drop_index("ix_wf_events_owner_created", table_name="workflow_execution_events")
    op.drop_index("ix_wf_events_exec_created", table_name="workflow_execution_events")
    op.drop_index(
        op.f("ix_workflow_execution_events_correlation_id"),
        table_name="workflow_execution_events",
    )
    op.drop_index(
        op.f("ix_workflow_execution_events_owner_id"),
        table_name="workflow_execution_events",
    )
    op.drop_index(
        op.f("ix_workflow_execution_events_workflow_id"),
        table_name="workflow_execution_events",
    )
    op.drop_index(
        op.f("ix_workflow_execution_events_execution_id"),
        table_name="workflow_execution_events",
    )
    op.drop_table("workflow_execution_events")

    if is_sqlite:
        with op.batch_alter_table("users", schema=None) as batch_op:
            batch_op.drop_column("is_admin")
    else:
        op.drop_column("users", "is_admin")
