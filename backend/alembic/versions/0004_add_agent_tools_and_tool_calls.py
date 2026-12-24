"""Add agent_tool_bindings and agent_execution_tool_calls tables.

Revision ID: 0004_add_agent_tools_and_tool_calls
Revises: 0003_create_agent_executions_table
Create Date: 2026-12-24 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004_add_agent_tools_and_tool_calls"
down_revision: str | Sequence[str] | None = "0003_create_agent_executions_table"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_tool_bindings",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("agent_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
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
            "length(trim(tool_name)) > 0",
            name=op.f("ck_agent_tool_bindings_tool_name_not_empty"),
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_agent_tool_bindings_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_tool_bindings")),
        sa.UniqueConstraint("agent_id", "tool_name", name="uq_agent_tool_bindings_agent_tool"),
    )
    op.create_index(
        op.f("ix_agent_tool_bindings_agent_id"),
        "agent_tool_bindings",
        ["agent_id"],
        unique=False,
    )

    op.create_table(
        "agent_execution_tool_calls",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("execution_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("agent_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("arguments_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("output_json", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "round_number >= 1",
            name=op.f("ck_agent_execution_tool_calls_round_number_positive"),
        ),
        sa.CheckConstraint(
            "sequence_number >= 1",
            name=op.f("ck_agent_execution_tool_calls_sequence_number_positive"),
        ),
        sa.CheckConstraint(
            "status IN ('succeeded', 'failed')",
            name=op.f("ck_agent_execution_tool_calls_status_valid"),
        ),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name=op.f("ck_agent_execution_tool_calls_duration_ms_nn"),
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_agent_execution_tool_calls_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["agent_executions.id"],
            name=op.f("fk_agent_execution_tool_calls_execution_id_agent_executions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_agent_execution_tool_calls_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_execution_tool_calls")),
    )
    op.create_index(
        op.f("ix_agent_execution_tool_calls_execution_id"),
        "agent_execution_tool_calls",
        ["execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_execution_tool_calls_agent_id"),
        "agent_execution_tool_calls",
        ["agent_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_execution_tool_calls_owner_id"),
        "agent_execution_tool_calls",
        ["owner_id"],
        unique=False,
    )
    op.create_index(
        "ix_agent_exec_tool_calls_exec_seq",
        "agent_execution_tool_calls",
        ["execution_id", "sequence_number"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_agent_exec_tool_calls_exec_seq", table_name="agent_execution_tool_calls")
    op.drop_index(
        op.f("ix_agent_execution_tool_calls_owner_id"),
        table_name="agent_execution_tool_calls",
    )
    op.drop_index(
        op.f("ix_agent_execution_tool_calls_agent_id"),
        table_name="agent_execution_tool_calls",
    )
    op.drop_index(
        op.f("ix_agent_execution_tool_calls_execution_id"),
        table_name="agent_execution_tool_calls",
    )
    op.drop_table("agent_execution_tool_calls")

    op.drop_index(op.f("ix_agent_tool_bindings_agent_id"), table_name="agent_tool_bindings")
    op.drop_table("agent_tool_bindings")
