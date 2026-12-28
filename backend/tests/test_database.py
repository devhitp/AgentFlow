"""Tests for database session management, User/Agent constraints, and Alembic migrations."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.core.security import hash_password
from app.db.session import DatabaseManager
from app.models import Agent, Base, User


async def test_session_management_commits_and_rolls_back(db_manager: DatabaseManager) -> None:
    with pytest.raises(RuntimeError, match="simulated failure"):
        async for session in db_manager.session():
            session.add(
                User(
                    email="rollback@example.com",
                    hashed_password=hash_password("ValidPass123!"),
                )
            )
            raise RuntimeError("simulated failure")

    async for session in db_manager.session():
        result = await session.execute(select(User).where(User.email == "rollback@example.com"))
        assert result.scalar_one_or_none() is None


async def test_user_creation_persists_uuid_and_timestamps(db_manager: DatabaseManager) -> None:
    async for session in db_manager.session():
        user = User(
            email="engineer@example.com",
            hashed_password=hash_password("StrongPass123!"),
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

        assert isinstance(user.id, UUID)
        assert user.email == "engineer@example.com"
        assert user.is_active is True
        assert user.created_at is not None
        assert user.updated_at is not None
        assert user.hashed_password != "StrongPass123!"
        assert user.hashed_password.startswith("$argon2id$")
        assert "hashed_password" not in repr(user)
        assert user.hashed_password not in repr(user)


async def test_duplicate_email_raises_integrity_error(db_manager: DatabaseManager) -> None:
    async for session in db_manager.session():
        session.add(
            User(
                email="dup@example.com",
                hashed_password=hash_password("StrongPass123!"),
            )
        )
        await session.commit()

    with pytest.raises(IntegrityError):
        async for session in db_manager.session():
            session.add(
                User(
                    email="dup@example.com",
                    hashed_password=hash_password("AnotherPass123!"),
                )
            )
            await session.commit()


async def test_agent_db_constraints_reject_invalid_values(db_manager: DatabaseManager) -> None:
    async for session in db_manager.session():
        user = User(
            email="constraint-owner@example.com",
            hashed_password=hash_password("StrongPass123!"),
        )
        session.add(user)
        await session.commit()
        owner_id = user.id

    with pytest.raises(IntegrityError):
        async for session in db_manager.session():
            session.add(
                Agent(
                    owner_id=owner_id,
                    name="Bad Temp",
                    system_prompt="Be helpful",
                    provider="ollama",
                    model_name="llama3.2",
                    temperature=2.5,
                    max_tokens=1024,
                )
            )
            await session.commit()


def test_alembic_configuration_and_offline_postgres_sql(
    capsys: pytest.CaptureFixture[str],
) -> None:
    backend_dir = Path(__file__).resolve().parent.parent
    alembic_ini = backend_dir / "alembic.ini"
    assert alembic_ini.is_file()

    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", "postgresql+asyncpg://user:pass@localhost:5432/agentflow")

    script = ScriptDirectory.from_config(cfg)
    revisions = [rev.revision for rev in script.walk_revisions()]
    assert revisions == [
        "0013_create_revoked_tokens_table",
        "0012_audit_log_trigger_and_composite_fks",
        "0011_add_organizations_and_audit_logs",
        "0010_add_advanced_orchestration",
        "0009_add_evaluation_and_benchmarking",
        "0008_add_observability_tables",
        "0007_add_durable_execution_and_approvals",
        "0006_add_rag_and_memory",
        "0005_create_workflows_tables",
        "0004_add_agent_tools_and_tool_calls",
        "0003_create_agent_executions_table",
        "0002_create_agents_table",
        "0001_create_users_table",
    ]

    command.upgrade(cfg, "head", sql=True)
    generated_sql = capsys.readouterr().out
    assert max(len(rev) for rev in revisions) == 40
    assert "version_num VARCHAR(255) NOT NULL" in generated_sql
    assert "version_num VARCHAR(32) NOT NULL" not in generated_sql
    assert "ck_workflow_nodes_ck_" not in generated_sql
    assert "ck_workflow_executions_ck_" not in generated_sql
    assert "ck_workflow_steps_ck_" not in generated_sql
    assert (
        "ALTER TABLE workflow_nodes DROP CONSTRAINT ck_workflow_nodes_type_valid" in generated_sql
    )
    assert (
        "ALTER TABLE workflow_executions DROP CONSTRAINT ck_workflow_executions_status_valid"
        in generated_sql
    )
    assert (
        "ALTER TABLE workflow_steps DROP CONSTRAINT ck_workflow_steps_status_valid" in generated_sql
    )
    assert "CREATE EXTENSION IF NOT EXISTS vector" in generated_sql
    assert "CREATE TABLE users" in generated_sql
    assert "CREATE TABLE agents" in generated_sql
    assert "CREATE TABLE agent_executions" in generated_sql
    assert "CREATE TABLE agent_tool_bindings" in generated_sql
    assert "CREATE TABLE agent_execution_tool_calls" in generated_sql
    assert "CREATE TABLE workflows" in generated_sql
    assert "CREATE TABLE workflow_nodes" in generated_sql
    assert "CREATE TABLE workflow_edges" in generated_sql
    assert "CREATE TABLE workflow_executions" in generated_sql
    assert "CREATE TABLE workflow_steps" in generated_sql
    assert "CREATE TABLE workflow_execution_jobs" in generated_sql
    assert "CREATE TABLE workflow_execution_approvals" in generated_sql
    assert "CREATE TABLE langgraph_checkpoints" in generated_sql
    assert "CREATE TABLE langgraph_checkpoint_writes" in generated_sql
    assert "CREATE TABLE workflow_execution_events" in generated_sql
    assert "CREATE TABLE worker_heartbeats" in generated_sql
    assert "CREATE TABLE evaluation_datasets" in generated_sql
    assert "CREATE TABLE evaluation_cases" in generated_sql
    assert "CREATE TABLE evaluation_suites" in generated_sql
    assert "CREATE TABLE evaluation_runs" in generated_sql
    assert "CREATE TABLE evaluation_case_results" in generated_sql
    assert "CREATE TABLE evaluation_jobs" in generated_sql
    assert "ON DELETE SET NULL (dataset_id)" in generated_sql
    assert "ON DELETE SET NULL (suite_id)" in generated_sql
    assert "ON DELETE SET NULL (case_id)" in generated_sql
    assert generated_sql.count("fk_eval_runs_dataset_owner") == 1
    assert generated_sql.count("fk_eval_runs_suite_owner") == 1
    assert generated_sql.count("fk_eval_case_results_case_owner") == 1
    assert "ck_evaluation_datasets_ck_" not in generated_sql
    assert "ck_evaluation_cases_ck_" not in generated_sql
    assert "ck_evaluation_suites_ck_" not in generated_sql
    assert "ck_evaluation_runs_ck_" not in generated_sql
    assert "ck_evaluation_case_results_ck_" not in generated_sql
    assert "ck_evaluation_jobs_ck_" not in generated_sql
    assert "is_admin" in generated_sql
    assert "ix_wf_events_exec_created" in generated_sql
    assert "ix_worker_hb_status_last" in generated_sql
    assert "awaiting_approval" in generated_sql
    assert "checkpoint_thread_id" in generated_sql
    assert "ix_wf_jobs_status_available" in generated_sql
    assert "ix_wf_approvals_owner_status_created" in generated_sql
    assert "CREATE TABLE knowledge_bases" in generated_sql
    assert "CREATE TABLE knowledge_documents" in generated_sql
    assert "CREATE TABLE document_chunks" in generated_sql
    assert "CREATE TABLE agent_knowledge_bindings" in generated_sql
    assert "CREATE TABLE agent_memories" in generated_sql
    assert "VECTOR(768)" in generated_sql or "vector(768)" in generated_sql
    assert "ix_document_chunks_embedding_hnsw" in generated_sql
    assert "hnsw" in generated_sql.lower()
    assert "retrieval_metadata_json" in generated_sql
    assert "UUID NOT NULL" in generated_sql
    assert "CREATE UNIQUE INDEX ix_users_email ON users (email)" in generated_sql
    assert "CREATE INDEX ix_agents_owner_id ON agents (owner_id)" in generated_sql
    assert "CREATE INDEX ix_agent_executions_owner_agent_created" in generated_sql
    assert "CREATE INDEX ix_agent_exec_tool_calls_exec_seq" in generated_sql
    assert "CREATE INDEX ix_wf_executions_owner_wf_created" in generated_sql
    assert "CREATE INDEX ix_workflow_steps_exec_seq" in generated_sql
    assert "FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE CASCADE" in generated_sql
    assert "FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE CASCADE" in generated_sql
    assert "TIMESTAMP WITH TIME ZONE" in generated_sql

    assert {
        "users",
        "agents",
        "agent_executions",
        "agent_tool_bindings",
        "agent_execution_tool_calls",
        "workflows",
        "workflow_nodes",
        "workflow_edges",
        "workflow_executions",
        "workflow_execution_jobs",
        "workflow_execution_approvals",
        "langgraph_checkpoints",
        "langgraph_checkpoint_writes",
        "workflow_execution_events",
        "worker_heartbeats",
        "evaluation_datasets",
        "evaluation_cases",
        "evaluation_suites",
        "evaluation_runs",
        "evaluation_case_results",
        "evaluation_jobs",
        "workflow_steps",
        "knowledge_bases",
        "knowledge_documents",
        "document_chunks",
        "agent_knowledge_bindings",
        "agent_memories",
    }.issubset(Base.metadata.tables.keys())


def test_alembic_online_upgrade_and_downgrade_roundtrip(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parent.parent
    db_file = tmp_path / "migration_roundtrip.db"

    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_file.as_posix()}")

    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0008_add_observability_tables")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0007_add_durable_execution_and_approvals")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0006_add_rag_and_memory")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0005_create_workflows_tables")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    assert db_file.is_file()


def test_0007_downgrade_blocks_incompatible_statuses_without_data_loss(tmp_path: Path) -> None:
    import sqlite3

    backend_dir = Path(__file__).resolve().parent.parent
    db_file = tmp_path / "downgrade_guard.db"

    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_file.as_posix()}")

    command.upgrade(cfg, "0007_add_durable_execution_and_approvals")

    # Seed user, workflow, one compatible ('succeeded') row, and one incompatible ('queued') row.
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "INSERT INTO users (id, email, hashed_password, is_active) VALUES (?, ?, ?, 1)",
            ("00000000-0000-0000-0000-000000000001", "dg@example.com", "$argon2id$stub"),
        )
        conn.execute(
            "INSERT INTO workflows (id, owner_id, name, is_active) VALUES (?, ?, ?, 1)",
            (
                "00000000-0000-0000-0000-000000000002",
                "00000000-0000-0000-0000-000000000001",
                "DG WF",
            ),
        )
        conn.execute(
            "INSERT INTO workflow_executions "
            "(id, workflow_id, owner_id, status, input_json, total_nodes, completed_nodes, "
            "attempt_count, max_attempts) VALUES (?, ?, ?, ?, '{}', 1, 0, 0, 3)",
            (
                "00000000-0000-0000-0000-000000000010",
                "00000000-0000-0000-0000-000000000002",
                "00000000-0000-0000-0000-000000000001",
                "queued",
            ),
        )
        conn.execute(
            "INSERT INTO workflow_executions "
            "(id, workflow_id, owner_id, status, input_json, total_nodes, completed_nodes, "
            "attempt_count, max_attempts) VALUES (?, ?, ?, ?, '{}', 1, 1, 1, 3)",
            (
                "00000000-0000-0000-0000-000000000011",
                "00000000-0000-0000-0000-000000000002",
                "00000000-0000-0000-0000-000000000001",
                "succeeded",
            ),
        )
        conn.commit()

    for bad_status in ("queued", "awaiting_approval", "cancel_requested"):
        with sqlite3.connect(db_file) as conn:
            conn.execute(
                "UPDATE workflow_executions SET status = ? WHERE id = ?",
                (bad_status, "00000000-0000-0000-0000-000000000010"),
            )
            conn.commit()

        with pytest.raises(RuntimeError, match=rf"workflow_executions\.status.*{bad_status}"):
            command.downgrade(cfg, "0006_add_rag_and_memory")

        with sqlite3.connect(db_file) as conn:
            ver = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            assert ver == "0007_add_durable_execution_and_approvals"
            cnt = conn.execute("SELECT COUNT(*) FROM workflow_executions").fetchone()[0]
            assert cnt == 2

    # Remove the incompatible row and confirm downgrade + re-upgrade preserve 'succeeded'.
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "DELETE FROM workflow_executions WHERE id = ?",
            ("00000000-0000-0000-0000-000000000010",),
        )
        conn.commit()

    command.downgrade(cfg, "0006_add_rag_and_memory")
    with sqlite3.connect(db_file) as conn:
        kept = conn.execute("SELECT status FROM workflow_executions").fetchall()
        assert kept == [("succeeded",)]

    command.upgrade(cfg, "head")
    with sqlite3.connect(db_file) as conn:
        kept_after = conn.execute("SELECT status FROM workflow_executions").fetchall()
        assert kept_after == [("succeeded",)]


def test_ordinary_test_database_url_stays_isolated_from_pg_env(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> None:
    """Ordinary fixtures must not silently switch to AGENTFLOW_TEST_DATABASE_URL."""
    monkeypatch.setenv(
        "AGENTFLOW_TEST_DATABASE_URL",
        "postgresql+asyncpg://placeholder:placeholder@127.0.0.1:5432/agentflow_test",
    )
    resolved_url = request.getfixturevalue("test_database_url")
    assert resolved_url.startswith("sqlite+aiosqlite:///")


def test_pg_schema_drift_detection() -> None:
    """Detect stale alembic_version markers without flagging valid older revisions."""
    from app.db.session import REQUIRED_TABLES
    from tests.test_postgres_integration import _detect_schema_drift

    head = "0009_add_evaluation_and_benchmarking"
    all_required = set(REQUIRED_TABLES)

    # Fresh empty database -> not drifted.
    assert _detect_schema_drift(
        current_revision=None,
        head_revision=head,
        app_tables=set(),
    ) == (False, "")

    # Healthy schema at head -> not drifted.
    assert _detect_schema_drift(
        current_revision=head,
        head_revision=head,
        app_tables=all_required,
    ) == (False, "")

    # Valid older revision with application tables present -> not drifted.
    assert _detect_schema_drift(
        current_revision="0006_add_rag_and_memory",
        head_revision=head,
        app_tables={"users", "workflows"},
    ) == (False, "")

    # Stale non-base marker with zero application tables -> drifted.
    drifted_empty, msg_empty = _detect_schema_drift(
        current_revision=head,
        head_revision=head,
        app_tables=set(),
    )
    assert drifted_empty is True
    assert "zero application tables" in msg_empty

    # Stale head marker missing evaluation_datasets -> drifted with table named.
    drifted_partial, msg_partial = _detect_schema_drift(
        current_revision=head,
        head_revision=head,
        app_tables=all_required - {"evaluation_datasets"},
    )
    assert drifted_partial is True
    assert "evaluation_datasets" in msg_partial
