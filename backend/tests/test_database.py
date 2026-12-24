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
    command.downgrade(cfg, "0007_add_durable_execution_and_approvals")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0006_add_rag_and_memory")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0005_create_workflows_tables")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    assert db_file.is_file()
