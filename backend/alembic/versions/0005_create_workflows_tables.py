"""Create workflows, nodes, edges, executions, and steps tables.

Revision ID: 0005_create_workflows_tables
Revises: 0004_add_agent_tools_and_tool_calls
Create Date: 2026-12-24 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_create_workflows_tables"
down_revision: str | Sequence[str] | None = "0004_add_agent_tools_and_tool_calls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "workflows",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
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
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_workflows_name_not_empty")),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_workflows_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflows")),
    )
    op.create_index(op.f("ix_workflows_owner_id"), "workflows", ["owner_id"], unique=False)

    op.create_table(
        "workflow_nodes",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workflow_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("node_key", sa.String(length=64), nullable=False),
        sa.Column("node_type", sa.String(length=16), nullable=False),
        sa.Column("agent_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("config", sa.JSON(), nullable=True),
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
            "node_type IN ('start', 'agent', 'end')",
            name=op.f("ck_workflow_nodes_type_valid"),
        ),
        sa.CheckConstraint(
            "length(trim(node_key)) > 0",
            name=op.f("ck_workflow_nodes_key_not_empty"),
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_workflow_nodes_agent_id_agents"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_id"],
            ["workflows.id"],
            name=op.f("fk_workflow_nodes_workflow_id_workflows"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_nodes")),
        sa.UniqueConstraint("workflow_id", "node_key", name="uq_workflow_nodes_workflow_key"),
    )
    op.create_index(
        op.f("ix_workflow_nodes_workflow_id"), "workflow_nodes", ["workflow_id"], unique=False
    )
    op.create_index(
        op.f("ix_workflow_nodes_agent_id"), "workflow_nodes", ["agent_id"], unique=False
    )

    op.create_table(
        "workflow_edges",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workflow_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_node_key", sa.String(length=64), nullable=False),
        sa.Column("target_node_key", sa.String(length=64), nullable=False),
        sa.Column("condition", sa.JSON(), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("priority >= 0", name=op.f("ck_workflow_edges_priority_nn")),
        sa.CheckConstraint(
            "source_node_key <> target_node_key",
            name=op.f("ck_workflow_edges_no_self_loop"),
        ),
        sa.ForeignKeyConstraint(
            ["workflow_id"],
            ["workflows.id"],
            name=op.f("fk_workflow_edges_workflow_id_workflows"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_edges")),
    )
    op.create_index(
        op.f("ix_workflow_edges_workflow_id"), "workflow_edges", ["workflow_id"], unique=False
    )

    op.create_table(
        "workflow_executions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workflow_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("input_json", sa.JSON(), nullable=False),
        sa.Column("output_json", sa.JSON(), nullable=True),
        sa.Column("current_node_key", sa.String(length=64), nullable=True),
        sa.Column("total_nodes", sa.Integer(), nullable=False),
        sa.Column("completed_nodes", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')",
            name=op.f("ck_workflow_executions_status_valid"),
        ),
        sa.CheckConstraint("total_nodes >= 0", name=op.f("ck_workflow_executions_total_nodes_nn")),
        sa.CheckConstraint(
            "completed_nodes >= 0",
            name=op.f("ck_workflow_executions_completed_nodes_nn"),
        ),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name=op.f("ck_workflow_executions_duration_ms_nn"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_workflow_executions_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_id"],
            ["workflows.id"],
            name=op.f("fk_workflow_executions_workflow_id_workflows"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_executions")),
    )
    op.create_index(
        op.f("ix_workflow_executions_workflow_id"),
        "workflow_executions",
        ["workflow_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_executions_owner_id"),
        "workflow_executions",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        "ix_wf_executions_owner_wf_created",
        "workflow_executions",
        ["owner_id", "workflow_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "workflow_steps",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workflow_execution_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("node_key", sa.String(length=64), nullable=False),
        sa.Column("agent_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("agent_execution_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("input_json", sa.JSON(), nullable=True),
        sa.Column("output_json", sa.JSON(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("sequence_number >= 1", name=op.f("ck_workflow_steps_seq_positive")),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')",
            name=op.f("ck_workflow_steps_status_valid"),
        ),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name=op.f("ck_workflow_steps_duration_ms_nn"),
        ),
        sa.ForeignKeyConstraint(
            ["agent_execution_id"],
            ["agent_executions.id"],
            name=op.f("fk_workflow_steps_agent_execution_id_agent_executions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_workflow_steps_agent_id_agents"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_execution_id"],
            ["workflow_executions.id"],
            name=op.f("fk_workflow_steps_workflow_execution_id_workflow_executions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_steps")),
    )
    op.create_index(
        op.f("ix_workflow_steps_workflow_execution_id"),
        "workflow_steps",
        ["workflow_execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_workflow_steps_agent_id"), "workflow_steps", ["agent_id"], unique=False
    )
    op.create_index(
        op.f("ix_workflow_steps_agent_execution_id"),
        "workflow_steps",
        ["agent_execution_id"],
        unique=False,
    )
    op.create_index(
        "ix_workflow_steps_exec_seq",
        "workflow_steps",
        ["workflow_execution_id", "sequence_number"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_workflow_steps_exec_seq", table_name="workflow_steps")
    op.drop_index(op.f("ix_workflow_steps_agent_execution_id"), table_name="workflow_steps")
    op.drop_index(op.f("ix_workflow_steps_agent_id"), table_name="workflow_steps")
    op.drop_index(op.f("ix_workflow_steps_workflow_execution_id"), table_name="workflow_steps")
    op.drop_table("workflow_steps")

    op.drop_index("ix_wf_executions_owner_wf_created", table_name="workflow_executions")
    op.drop_index(op.f("ix_workflow_executions_owner_id"), table_name="workflow_executions")
    op.drop_index(op.f("ix_workflow_executions_workflow_id"), table_name="workflow_executions")
    op.drop_table("workflow_executions")

    op.drop_index(op.f("ix_workflow_edges_workflow_id"), table_name="workflow_edges")
    op.drop_table("workflow_edges")

    op.drop_index(op.f("ix_workflow_nodes_agent_id"), table_name="workflow_nodes")
    op.drop_index(op.f("ix_workflow_nodes_workflow_id"), table_name="workflow_nodes")
    op.drop_table("workflow_nodes")

    op.drop_index(op.f("ix_workflows_owner_id"), table_name="workflows")
    op.drop_table("workflows")
