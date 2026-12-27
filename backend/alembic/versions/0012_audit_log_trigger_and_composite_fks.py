"""Append-only audit log trigger and composite owner-scoped foreign keys.

Phase 5: Add a PostgreSQL trigger rejecting UPDATE and DELETE on audit_logs so
historical audit evidence cannot be silently altered or removed.

Phase 6: Add composite owner-scoped foreign keys on core tables so the DB layer
enforces tenant boundaries that the service layer already enforces:

- workflow_executions: (workflow_id, owner_id) -> workflows (id, owner_id)
- workflow_steps:    (workflow_execution_id, owner_id) -> workflow_executions (id, owner_id)
- agent_executions:  (agent_id, owner_id) -> agents (id, owner_id)

PostgreSQL 15+ supports column-list ON DELETE SET NULL (local_col) so owner_id
stays NOT NULL while cascade deletes remain orderly. SQLite lacks column-list
SET NULL, so composite FKs are only added on PostgreSQL; the service layer
detaches nullable FKs before deletion as documented in .claude/rules/database.md.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012_audit_log_trigger_and_composite_fks"
down_revision: str | Sequence[str] | None = "0011_add_organizations_and_audit_logs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_AUDIT_LOG_TRIGGER_NAME = "trg_audit_logs_append_only"
_AUDIT_LOG_FUNCTION_NAME = "fn_reject_audit_log_mutation"


def _audit_function_sql() -> str:
    return f"""
CREATE OR REPLACE FUNCTION {_AUDIT_LOG_FUNCTION_NAME}()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'audit_logs is append-only: DELETE is prohibited';
    END IF;
    -- Allow the FK ON DELETE SET NULL cascade to nullify organization_id
    -- only; every other column must remain immutable.
    IF NEW.organization_id IS DISTINCT FROM OLD.organization_id
       AND NEW.organization_id IS NOT NULL THEN
        RAISE EXCEPTION 'audit_logs is append-only: re-linking organization_id is prohibited';
    END IF;
    IF NEW.action IS DISTINCT FROM OLD.action
       OR NEW.resource_type IS DISTINCT FROM OLD.resource_type
       OR NEW.resource_id IS DISTINCT FROM OLD.resource_id
       OR NEW.actor_id IS DISTINCT FROM OLD.actor_id
       OR NEW.metadata_json IS DISTINCT FROM OLD.metadata_json
       OR NEW.correlation_id IS DISTINCT FROM OLD.correlation_id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'audit_logs is append-only: UPDATE of immutable columns is prohibited';
    END IF;
    RETURN NEW;
END;
$$;
"""


def _audit_trigger_sql() -> str:
    return f"""
CREATE TRIGGER {_AUDIT_LOG_TRIGGER_NAME}
BEFORE UPDATE OR DELETE ON audit_logs
FOR EACH ROW
EXECUTE FUNCTION {_AUDIT_LOG_FUNCTION_NAME}();
"""


def _drop_audit_trigger_sql() -> str:
    return f"""
DROP TRIGGER IF EXISTS {_AUDIT_LOG_TRIGGER_NAME} ON audit_logs;
DROP FUNCTION IF EXISTS {_AUDIT_LOG_FUNCTION_NAME}();
"""


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    # --- Phase 5: append-only audit log trigger (PostgreSQL only) ---
    if is_postgres:
        # asyncpg cannot execute multiple statements in a single call, so split
        # function and trigger creation into separate execute calls.
        op.execute(_audit_function_sql())
        op.execute(_audit_trigger_sql())

    # --- Phase 6: composite owner-scoped foreign keys (PostgreSQL only) ---
    if is_postgres:
        # Add owner_id to workflow_steps (nullable first for backfill).
        op.execute("ALTER TABLE workflow_steps ADD COLUMN owner_id UUID")
        op.execute(
            "UPDATE workflow_steps ws "
            "SET owner_id = we.owner_id "
            "FROM workflow_executions we "
            "WHERE ws.workflow_execution_id = we.id"
        )
        op.execute(
            "DO $$ BEGIN "
            "IF EXISTS (SELECT 1 FROM workflow_steps WHERE owner_id IS NULL) THEN "
            "RAISE EXCEPTION 'orphaned workflow_steps exist with no owner'; "
            "END IF; "
            "END $$;"
        )
        op.execute("ALTER TABLE workflow_steps ALTER COLUMN owner_id SET NOT NULL")
        # Ensure referenced (id, owner_id) pairs are unique so the composite
        # FKs can be added.
        op.execute("ALTER TABLE agents ADD CONSTRAINT uq_agents_id_owner UNIQUE (id, owner_id)")
        op.execute("ALTER TABLE workflows ADD CONSTRAINT uq_workflows_id_owner UNIQUE (id, owner_id)")
        op.execute("ALTER TABLE workflow_executions ADD CONSTRAINT uq_workflow_executions_id_owner UNIQUE (id, owner_id)")
        op.execute(
            "ALTER TABLE agent_executions "
            "ADD CONSTRAINT fk_agent_executions_agent_owner "
            "FOREIGN KEY (agent_id, owner_id) "
            "REFERENCES agents (id, owner_id) "
            "ON DELETE CASCADE"
        )
        op.execute(
            "ALTER TABLE workflow_executions "
            "ADD CONSTRAINT fk_workflow_executions_workflow_owner "
            "FOREIGN KEY (workflow_id, owner_id) "
            "REFERENCES workflows (id, owner_id) "
            "ON DELETE CASCADE"
        )
        op.execute(
            "ALTER TABLE workflow_steps "
            "ADD CONSTRAINT fk_workflow_steps_exec_owner "
            "FOREIGN KEY (workflow_execution_id, owner_id) "
            "REFERENCES workflow_executions (id, owner_id) "
            "ON DELETE CASCADE"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if not op.get_context().as_sql:
        # Preflight: refuse to downgrade if audit evidence exists.
        audit_count = int(
            bind.execute(sa.text("SELECT COUNT(*) FROM audit_logs")).scalar_one()
        )
        if audit_count > 0:
            raise RuntimeError(
                "Cannot safely downgrade past 0012 while audit_logs contains "
                f"{audit_count} row(s). Export or remove audit evidence explicitly "
                "before downgrading."
            )

    is_postgres = bind.dialect.name == "postgresql"

    if is_postgres:
        op.execute("ALTER TABLE workflow_steps DROP CONSTRAINT fk_workflow_steps_exec_owner")
        op.execute("ALTER TABLE workflow_executions DROP CONSTRAINT fk_workflow_executions_workflow_owner")
        op.execute("ALTER TABLE agent_executions DROP CONSTRAINT fk_agent_executions_agent_owner")
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_append_only ON audit_logs")
        op.execute("DROP FUNCTION IF EXISTS fn_reject_audit_log_mutation()")
        # Revert workflow_steps owner_id column.
        op.execute("ALTER TABLE workflow_steps DROP COLUMN IF EXISTS owner_id")
        # Revert unique constraints.
        op.execute("ALTER TABLE workflow_executions DROP CONSTRAINT IF EXISTS uq_workflow_executions_id_owner")
        op.execute("ALTER TABLE workflows DROP CONSTRAINT IF EXISTS uq_workflows_id_owner")
        op.execute("ALTER TABLE agents DROP CONSTRAINT IF EXISTS uq_agents_id_owner")
