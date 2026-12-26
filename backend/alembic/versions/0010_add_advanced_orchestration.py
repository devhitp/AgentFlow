"""Add supervisor node type and delegated step lineage for advanced orchestration.

Revision ID: 0010_add_advanced_orchestration
Revises: 0009_add_evaluation_and_benchmarking
Create Date: 2026-12-26 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010_add_advanced_orchestration"
down_revision: str | Sequence[str] | None = "0009_add_evaluation_and_benchmarking"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    with op.batch_alter_table("workflow_nodes") as batch_op:
        batch_op.drop_constraint(op.f("ck_workflow_nodes_type_valid"), type_="check")
        batch_op.create_check_constraint(
            op.f("ck_workflow_nodes_type_valid"),
            "node_type IN ('start', 'agent', 'approval', 'supervisor', 'end')",
        )

    with op.batch_alter_table("workflow_steps") as batch_op:
        batch_op.add_column(sa.Column("parent_step_id", sa.Uuid(as_uuid=True), nullable=True))
        batch_op.add_column(sa.Column("task_metadata_json", sa.JSON(), nullable=True))
        batch_op.create_index(
            op.f("ix_workflow_steps_parent_step_id"),
            ["parent_step_id"],
            unique=False,
        )
        batch_op.create_foreign_key(
            op.f("fk_workflow_steps_parent_step_id_workflow_steps"),
            "workflow_steps",
            ["parent_step_id"],
            ["id"],
            ondelete="SET NULL" if is_postgres else None,
        )


def downgrade() -> None:
    bind = op.get_bind()
    supervisor_count = int(
        bind.execute(
            sa.text("SELECT COUNT(*) FROM workflow_nodes WHERE node_type = 'supervisor'")
        ).scalar_one()
    )
    if supervisor_count > 0:
        raise RuntimeError(
            "Cannot downgrade past 0010_add_advanced_orchestration while "
            f"{supervisor_count} supervisor workflow_node row(s) exist."
        )

    with op.batch_alter_table("workflow_steps") as batch_op:
        batch_op.drop_constraint(
            op.f("fk_workflow_steps_parent_step_id_workflow_steps"),
            type_="foreignkey",
        )
        batch_op.drop_index(op.f("ix_workflow_steps_parent_step_id"))
        batch_op.drop_column("task_metadata_json")
        batch_op.drop_column("parent_step_id")

    with op.batch_alter_table("workflow_nodes") as batch_op:
        batch_op.drop_constraint(op.f("ck_workflow_nodes_type_valid"), type_="check")
        batch_op.create_check_constraint(
            op.f("ck_workflow_nodes_type_valid"),
            "node_type IN ('start', 'agent', 'approval', 'end')",
        )
