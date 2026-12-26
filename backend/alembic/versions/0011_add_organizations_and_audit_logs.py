"""Add organizations, RBAC memberships, and append-only audit logs tables.

Revision ID: 0011_add_organizations_and_audit_logs
Revises: 0010_add_advanced_orchestration
Create Date: 2026-12-26 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011_add_organizations_and_audit_logs"
down_revision: str | Sequence[str] | None = "0010_add_advanced_orchestration"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("max_agents", sa.Integer(), server_default="50", nullable=False),
        sa.Column("max_workflows", sa.Integer(), server_default="50", nullable=False),
        sa.Column("max_daily_executions", sa.Integer(), server_default="500", nullable=False),
        sa.Column("allowed_providers_json", sa.JSON(), nullable=True),
        sa.Column(
            "created_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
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
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_organizations_name_not_empty")),
        sa.CheckConstraint("length(trim(slug)) > 0", name=op.f("ck_organizations_slug_not_empty")),
        sa.CheckConstraint("max_agents >= 1", name=op.f("ck_organizations_max_agents_pos")),
        sa.CheckConstraint("max_workflows >= 1", name=op.f("ck_organizations_max_workflows_pos")),
        sa.CheckConstraint(
            "max_daily_executions >= 1", name=op.f("ck_organizations_max_daily_execs_pos")
        ),
        sa.UniqueConstraint("slug", name=op.f("uq_organizations_slug")),
    )
    op.create_index(op.f("ix_organizations_slug"), "organizations", ["slug"], unique=True)
    op.create_index(
        op.f("ix_organizations_created_by_id"), "organizations", ["created_by_id"], unique=False
    )

    op.create_table(
        "organization_members",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=20), server_default="viewer", nullable=False),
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
            "role IN ('owner', 'admin', 'developer', 'viewer')",
            name=op.f("ck_organization_members_role_valid"),
        ),
        sa.UniqueConstraint(
            "organization_id",
            "user_id",
            name=op.f("uq_organization_members_org_user"),
        ),
    )
    op.create_index(
        op.f("ix_organization_members_organization_id"),
        "organization_members",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_organization_members_user_id"),
        "organization_members",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "actor_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("resource_type", sa.String(length=48), nullable=False),
        sa.Column("resource_id", sa.String(length=128), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        op.f("ix_audit_logs_org_created"),
        "audit_logs",
        ["organization_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_audit_logs_actor_created"),
        "audit_logs",
        ["actor_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_audit_logs_action_created"),
        "audit_logs",
        ["action", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()
    org_count = int(bind.execute(sa.text("SELECT COUNT(*) FROM organizations")).scalar_one())
    audit_count = int(bind.execute(sa.text("SELECT COUNT(*) FROM audit_logs")).scalar_one())
    if org_count > 0 or audit_count > 0:
        raise RuntimeError(
            "Cannot downgrade past 0011_add_organizations_and_audit_logs while "
            f"{org_count} organization(s) and {audit_count} audit_log(s) exist."
        )

    op.drop_index(op.f("ix_audit_logs_action_created"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_actor_created"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_org_created"), table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index(op.f("ix_organization_members_user_id"), table_name="organization_members")
    op.drop_index(
        op.f("ix_organization_members_organization_id"), table_name="organization_members"
    )
    op.drop_table("organization_members")

    op.drop_index(op.f("ix_organizations_created_by_id"), table_name="organizations")
    op.drop_index(op.f("ix_organizations_slug"), table_name="organizations")
    op.drop_table("organizations")
