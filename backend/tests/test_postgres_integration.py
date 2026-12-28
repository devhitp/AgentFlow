"""Real PostgreSQL integration tests (skipped ONLY when AGENTFLOW_TEST_DATABASE_URL is unset).

Run against a dedicated isolated PostgreSQL database with pgvector installed:

    $env:AGENTFLOW_TEST_DATABASE_URL="postgresql+asyncpg://agentflow_user:PASS@127.0.0.1:5432/agentflow_test"
    pytest -v -m postgres

Never point AGENTFLOW_TEST_DATABASE_URL at a production database.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.exc import DatabaseError, IntegrityError

from alembic import command
from app.core.config import Settings
from app.core.security import hash_password
from app.db.session import REQUIRED_TABLES, DatabaseManager
from app.knowledge.retrieval import PgVectorRetrievalRepository
from app.main import create_app
from app.models import (
    DocumentChunk,
    EvaluationCase,
    EvaluationCaseResult,
    EvaluationDataset,
    EvaluationJob,
    EvaluationRun,
    EvaluationSuite,
    KnowledgeBase,
    KnowledgeDocument,
    User,
    Workflow,
    WorkflowExecution,
    WorkflowExecutionApproval,
    WorkflowExecutionJob,
)
from app.services.approval_service import ApprovalService
from app.services.organization_service import OrganizationService
from app.workflows.checkpointer import AsyncSQLAlchemyCheckpointSaver
from app.workflows.events import ExecutionEventRecorder
from app.workflows.queue import RetryPolicyConfig, WorkflowJobQueue

pytestmark = pytest.mark.postgres

_PG_URL = os.environ.get("AGENTFLOW_TEST_DATABASE_URL", "")
_IS_POSTGRES = _PG_URL.startswith("postgresql+asyncpg://")
_REQUIRED_TEST_DB_NAME = "agentflow_test"


def _require_postgres() -> str:
    if not _IS_POSTGRES:
        pytest.skip(
            "Live PostgreSQL integration tests require AGENTFLOW_TEST_DATABASE_URL "
            "starting with postgresql+asyncpg://"
        )
    parsed = urlparse(_PG_URL)
    db_name = parsed.path.lstrip("/")
    if db_name != _REQUIRED_TEST_DB_NAME:
        raise RuntimeError(
            "Refusing to run destructive PostgreSQL integration tests against "
            f"database '{db_name or '<empty>'}'. "
            f"AGENTFLOW_TEST_DATABASE_URL must target '{_REQUIRED_TEST_DB_NAME}'."
        )
    return _PG_URL


def _build_alembic_config(url: str) -> Config:
    backend_dir = Path(__file__).resolve().parent.parent
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    # Escape '%' so passwords containing percent signs do not trigger ConfigParser interpolation.
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


async def _alembic_upgrade(cfg: Config, revision: str) -> None:
    # Alembic env.py calls asyncio.run(), which conflicts with pytest-asyncio's active loop.
    await asyncio.to_thread(command.upgrade, cfg, revision)


async def _alembic_downgrade(cfg: Config, revision: str) -> None:
    # Alembic env.py calls asyncio.run(), which conflicts with pytest-asyncio's active loop.
    await asyncio.to_thread(command.downgrade, cfg, revision)


def _pg_settings(url: str) -> Settings:
    return Settings(
        app_name="AgentFlow API",
        app_version="0.9.0",
        environment="test",
        debug=False,
        log_level="WARNING",
        cors_origins=["http://localhost:3000"],
        database_url=url,
        jwt_secret_key="test-only-jwt-secret-key-minimum-32-chars!",
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
        database_pool_size=5,
        database_max_overflow=5,
        database_pool_timeout_seconds=10.0,
        database_pool_recycle_seconds=300,
        database_connect_timeout_seconds=5.0,
    )


_DOUBLE_PREFIX_CHECK_REGEX = "^ck_.+_ck_"
_logger = logging.getLogger(__name__)


def _detect_schema_drift(
    *,
    current_revision: str | None,
    head_revision: str | None,
    app_tables: set[str],
    required_tables: tuple[str, ...] = REQUIRED_TABLES,
) -> tuple[bool, str]:
    """Return ``(is_drifted, diagnostic_message)`` for an Alembic-managed test DB.

    Detects stale ``alembic_version`` markers left behind when application tables were
    dropped (for example, by an earlier ``Base.metadata.drop_all()`` run) without
    masking legitimate older revisions whose tables are still present.
    """
    if current_revision is not None and not app_tables:
        return (
            True,
            f"alembic_version is '{current_revision}' but zero application tables exist.",
        )
    if head_revision is not None and current_revision == head_revision:
        missing = sorted(set(required_tables) - app_tables)
        if missing:
            return (
                True,
                f"alembic_version is at head '{head_revision}' but required tables are "
                f"missing: {', '.join(missing)}.",
            )
    return False, ""


async def _assert_current_database_is_test_db(manager: DatabaseManager) -> None:
    """Defense-in-depth SQL check ensuring destructive ops only target agentflow_test."""
    async with manager.engine.connect() as conn:
        current_db = (await conn.execute(text("SELECT current_database()"))).scalar_one()
    if current_db != _REQUIRED_TEST_DB_NAME:
        raise RuntimeError(
            "Refusing to run destructive PostgreSQL test recovery against database "
            f"'{current_db}'. Expected '{_REQUIRED_TEST_DB_NAME}'."
        )


async def _drop_all_tables_in_current_schema(manager: DatabaseManager) -> None:
    """Drop all tables (including alembic_version) strictly inside verified agentflow_test."""
    await _assert_current_database_is_test_db(manager)
    async with manager.engine.begin() as conn:
        tables = await conn.run_sync(lambda c: list(inspect(c).get_table_names()))
        if not tables:
            return
        preparer = conn.dialect.identifier_preparer
        quoted = ", ".join(preparer.quote(t) for t in tables)
        await conn.execute(text(f"DROP TABLE IF EXISTS {quoted} CASCADE"))


async def _prepare_clean_test_db(url: str, cfg: Config) -> None:
    """Verify agentflow_test identity, recover drifted schemas safely, then downgrade/upgrade."""
    head_rev = ScriptDirectory.from_config(cfg).get_current_head()
    pre_db = DatabaseManager(_pg_settings(url))
    drifted = False
    drift_reason = ""
    try:
        await _assert_current_database_is_test_db(pre_db)
        async with pre_db.engine.connect() as conn:
            all_tables = set(await conn.run_sync(lambda c: inspect(c).get_table_names()))
            has_version_table = "alembic_version" in all_tables
            app_tables = all_tables - {"alembic_version"}
            current_rev: str | None = None
            if has_version_table:
                current_rev = (
                    await conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1"))
                ).scalar_one_or_none()
        drifted, drift_reason = _detect_schema_drift(
            current_revision=current_rev,
            head_revision=head_rev,
            app_tables=app_tables,
        )
        if drifted:
            _logger.warning(
                "Detected drifted schema in disposable test DB '%s' (%s) "
                "Reinitializing schema cleanly before running PostgreSQL tests.",
                _REQUIRED_TEST_DB_NAME,
                drift_reason,
            )
            await _drop_all_tables_in_current_schema(pre_db)
        elif app_tables:
            await _truncate_all_tables(pre_db)
    finally:
        await pre_db.dispose()

    if drifted:
        await _alembic_upgrade(cfg, "head")
        return

    await _alembic_downgrade(cfg, "base")
    await _alembic_upgrade(cfg, "head")


async def _truncate_all_tables(manager: DatabaseManager) -> None:
    """Clear all application table rows in agentflow_test without dropping alembic_version."""
    await _assert_current_database_is_test_db(manager)
    async with manager.engine.begin() as conn:
        tables = await conn.run_sync(
            lambda c: [t for t in inspect(c).get_table_names() if t != "alembic_version"]
        )
        if not tables:
            return
        preparer = conn.dialect.identifier_preparer
        quoted = ", ".join(preparer.quote(t) for t in tables)
        await conn.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))


@pytest.fixture
async def pg_db() -> AsyncIterator[DatabaseManager]:
    url = _require_postgres()
    cfg = _build_alembic_config(url)

    await _prepare_clean_test_db(url, cfg)

    manager = DatabaseManager(_pg_settings(url))
    try:
        yield manager
    finally:
        try:
            await _truncate_all_tables(manager)
        finally:
            await manager.dispose()


async def test_pg_migrations_schema_pgvector_and_downgrade() -> None:
    url = _require_postgres()
    cfg = _build_alembic_config(url)

    await _prepare_clean_test_db(url, cfg)
    await _alembic_downgrade(cfg, "base")

    # Verify workflow_nodes constraints at 0006, across 0007 upgrade, and 0007 downgrade.
    await _alembic_upgrade(cfg, "0006_add_rag_and_memory")
    manager = DatabaseManager(_pg_settings(url))
    try:
        async with manager.engine.connect() as conn:
            rows_0006 = (
                await conn.execute(
                    text(
                        "SELECT conname, pg_get_constraintdef(oid) "
                        "FROM pg_constraint WHERE conrelid = 'workflow_nodes'::regclass"
                    )
                )
            ).all()
            cons_0006 = {name: defn for name, defn in rows_0006}
            assert "ck_workflow_nodes_type_valid" in cons_0006
            assert "approval" not in cons_0006["ck_workflow_nodes_type_valid"]
            assert not any("ck_workflow_nodes_ck_" in name for name in cons_0006)
            unrelated_0006 = {name for name in cons_0006 if name != "ck_workflow_nodes_type_valid"}
    finally:
        await manager.dispose()

    await _alembic_upgrade(cfg, "0007_add_durable_execution_and_approvals")
    manager = DatabaseManager(_pg_settings(url))
    try:
        async with manager.engine.connect() as conn:
            rows_0007 = (
                await conn.execute(
                    text(
                        "SELECT conname, pg_get_constraintdef(oid) "
                        "FROM pg_constraint WHERE conrelid = 'workflow_nodes'::regclass"
                    )
                )
            ).all()
            cons_0007 = {name: defn for name, defn in rows_0007}
            assert "ck_workflow_nodes_type_valid" in cons_0007
            assert "approval" in cons_0007["ck_workflow_nodes_type_valid"]
            assert unrelated_0006.issubset(cons_0007.keys())
            assert not any("_ck_" in name for name in cons_0007)

            # Confirm no actual double-prefixed CHECK constraints exist (avoid LIKE '_' wildcard).
            bad_cons = (
                (
                    await conn.execute(
                        text(
                            "SELECT conname FROM pg_constraint "
                            "WHERE connamespace = current_schema()::regnamespace "
                            "AND conname ~ :pattern"
                        ),
                        {"pattern": _DOUBLE_PREFIX_CHECK_REGEX},
                    )
                )
                .scalars()
                .all()
            )
            assert bad_cons == []

            # Regression check: regex flags double-prefixed ck_ names, never 'checksum' names.
            matches = (
                await conn.execute(
                    text(
                        "SELECT name, (name ~ :pattern) AS is_bad FROM (VALUES "
                        "('ck_workflow_executions_ck_workflow_executions_status_valid'), "
                        "('ck_workflow_nodes_ck_workflow_nodes_type_valid'), "
                        "('knowledge_documents_checksum_sha256_not_null'), "
                        "('ck_workflow_executions_status_valid'), "
                        "('ck_knowledge_documents_checksum_valid')"
                        ") AS t(name)"
                    ),
                    {"pattern": _DOUBLE_PREFIX_CHECK_REGEX},
                )
            ).all()
            match_map = {name: bool(is_bad) for name, is_bad in matches}
            assert match_map["ck_workflow_executions_ck_workflow_executions_status_valid"] is True
            assert match_map["ck_workflow_nodes_ck_workflow_nodes_type_valid"] is True
            assert match_map["knowledge_documents_checksum_sha256_not_null"] is False
            assert match_map["ck_workflow_executions_status_valid"] is False
            assert match_map["ck_knowledge_documents_checksum_valid"] is False
    finally:
        await manager.dispose()

    # Data-safe downgrade check: use schema-exact Core SQL matching revision 0007
    # (current User ORM includes is_admin, which is only added in revision 0008).
    user_id = uuid4()
    workflow_id = uuid4()
    queued_id = uuid4()
    done_id = uuid4()
    now = datetime.now(UTC)

    manager = DatabaseManager(_pg_settings(url))
    try:
        async with manager.engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO users (id, email, hashed_password, is_active, created_at, "
                    "updated_at) VALUES (:id, :email, :hashed_password, :is_active, "
                    ":created_at, :updated_at)"
                ),
                {
                    "id": user_id,
                    "email": "pg-dg@example.com",
                    "hashed_password": hash_password("StrongPass123!"),
                    "is_active": True,
                    "created_at": now,
                    "updated_at": now,
                },
            )
            await conn.execute(
                text(
                    "INSERT INTO workflows (id, owner_id, name, is_active, created_at, "
                    "updated_at) VALUES (:id, :owner_id, :name, :is_active, "
                    ":created_at, :updated_at)"
                ),
                {
                    "id": workflow_id,
                    "owner_id": user_id,
                    "name": "DG WF",
                    "is_active": True,
                    "created_at": now,
                    "updated_at": now,
                },
            )
            await conn.execute(
                text(
                    "INSERT INTO workflow_executions "
                    "(id, workflow_id, owner_id, status, input_json, total_nodes, "
                    "completed_nodes, attempt_count, max_attempts, created_at, updated_at) "
                    "VALUES (:id, :workflow_id, :owner_id, :status, CAST(:input_json AS json), "
                    ":total_nodes, :completed_nodes, :attempt_count, :max_attempts, "
                    ":created_at, :updated_at)"
                ),
                [
                    {
                        "id": queued_id,
                        "workflow_id": workflow_id,
                        "owner_id": user_id,
                        "status": "queued",
                        "input_json": '{"message": "queued"}',
                        "total_nodes": 1,
                        "completed_nodes": 0,
                        "attempt_count": 0,
                        "max_attempts": 3,
                        "created_at": now,
                        "updated_at": now,
                    },
                    {
                        "id": done_id,
                        "workflow_id": workflow_id,
                        "owner_id": user_id,
                        "status": "succeeded",
                        "input_json": '{"message": "done"}',
                        "total_nodes": 1,
                        "completed_nodes": 1,
                        "attempt_count": 1,
                        "max_attempts": 3,
                        "created_at": now,
                        "updated_at": now,
                    },
                ],
            )
    finally:
        await manager.dispose()

    with pytest.raises(RuntimeError, match=r"workflow_executions\.status.*queued"):
        await _alembic_downgrade(cfg, "0006_add_rag_and_memory")

    # Verify the blocked downgrade preserved both rows and kept revision at 0007.
    manager = DatabaseManager(_pg_settings(url))
    try:
        async with manager.engine.begin() as conn:
            rev = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
            assert rev == "0007_add_durable_execution_and_approvals"
            cnt = (
                await conn.execute(text("SELECT COUNT(*) FROM workflow_executions"))
            ).scalar_one()
            assert cnt == 2
            await conn.execute(
                text("DELETE FROM workflow_executions WHERE id = :id"),
                {"id": queued_id},
            )
    finally:
        await manager.dispose()

    # Now only compatible ('succeeded') row remains; downgrade and re-upgrade must preserve it.
    await _alembic_downgrade(cfg, "0006_add_rag_and_memory")
    manager = DatabaseManager(_pg_settings(url))
    try:
        async with manager.engine.connect() as conn:
            rows_down = (
                await conn.execute(
                    text(
                        "SELECT conname, pg_get_constraintdef(oid) "
                        "FROM pg_constraint WHERE conrelid = 'workflow_nodes'::regclass"
                    )
                )
            ).all()
            cons_down = {name: defn for name, defn in rows_down}
            assert "ck_workflow_nodes_type_valid" in cons_down
            assert "approval" not in cons_down["ck_workflow_nodes_type_valid"]
            assert unrelated_0006.issubset(cons_down.keys())
            kept_status = (
                await conn.execute(text("SELECT status FROM workflow_executions"))
            ).scalar_one()
            assert kept_status == "succeeded"
    finally:
        await manager.dispose()

    await _alembic_upgrade(cfg, "head")
    manager = DatabaseManager(_pg_settings(url))
    try:
        async with manager.engine.connect() as conn:
            kept_after_up = (
                await conn.execute(text("SELECT status FROM workflow_executions"))
            ).scalar_one()
            assert kept_after_up == "succeeded"
        await _truncate_all_tables(manager)
    finally:
        await manager.dispose()

    manager = DatabaseManager(_pg_settings(url))
    try:
        ok, latency_ms, err = await manager.ping()
        assert ok is True
        assert latency_ms is not None
        assert err is None

        schema_ok, missing = await manager.check_schema()
        assert schema_ok is True, f"Missing tables: {missing}"

        pgvector_state = await manager.check_pgvector()
        assert pgvector_state == "available", f"Expected pgvector available, got {pgvector_state}"

        pool = manager.pool_status()
        assert pool["dialect"] == "postgresql"

        # Verify rollback cleans up uncommitted writes.
        with pytest.raises(RuntimeError, match="force rollback"):
            async for session in manager.session():
                session.add(
                    User(
                        email="pg-rollback@example.com",
                        hashed_password=hash_password("StrongPass123!"),
                    )
                )
                await session.flush()
                raise RuntimeError("force rollback")

        async with manager.engine.connect() as conn:
            res = await conn.execute(
                text("SELECT count(*) FROM users WHERE email = 'pg-rollback@example.com'")
            )
            assert res.scalar_one() == 0
    finally:
        await manager.dispose()

    await _alembic_downgrade(cfg, "0007_add_durable_execution_and_approvals")
    manager = DatabaseManager(_pg_settings(url))
    try:
        async with manager.engine.connect() as conn:
            # Verify the longest revision ID (40 chars) is stored cleanly in alembic_version.
            stored_rev = (
                await conn.execute(text("SELECT version_num FROM alembic_version"))
            ).scalar_one()
            assert stored_rev == "0007_add_durable_execution_and_approvals"
            assert len(stored_rev) == 40

            max_len = (
                await conn.execute(
                    text(
                        "SELECT character_maximum_length FROM information_schema.columns "
                        "WHERE table_schema = current_schema() "
                        "AND table_name = 'alembic_version' "
                        "AND column_name = 'version_num'"
                    )
                )
            ).scalar_one()
            assert max_len is not None and max_len >= 255
    finally:
        await manager.dispose()

    await _alembic_upgrade(cfg, "head")

    # Simulate an existing PostgreSQL DB created with Alembic's legacy VARCHAR(32) column at 0002.
    await _alembic_downgrade(cfg, "0002_create_agents_table")
    manager = DatabaseManager(_pg_settings(url))
    try:
        async with manager.engine.begin() as conn:
            await conn.execute(
                text("ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(32)")
            )
    finally:
        await manager.dispose()

    expected_head = ScriptDirectory.from_config(cfg).get_current_head()
    assert expected_head is not None
    await _alembic_upgrade(cfg, "head")
    manager = DatabaseManager(_pg_settings(url))
    try:
        async with manager.engine.connect() as conn:
            final_rev = (
                await conn.execute(text("SELECT version_num FROM alembic_version"))
            ).scalar_one()
            assert final_rev == expected_head
            widened_len = (
                await conn.execute(
                    text(
                        "SELECT character_maximum_length FROM information_schema.columns "
                        "WHERE table_schema = current_schema() "
                        "AND table_name = 'alembic_version' "
                        "AND column_name = 'version_num'"
                    )
                )
            ).scalar_one()
            assert widened_len is not None and widened_len >= 255
    finally:
        await manager.dispose()


async def test_pg_concurrent_skip_locked_job_claiming_and_lease_recovery(
    pg_db: DatabaseManager,
) -> None:
    async with pg_db.session_factory() as session:
        user = User(email="pg-queue@example.com", hashed_password=hash_password("StrongPass123!"))
        session.add(user)
        await session.flush()
        wf = Workflow(owner_id=user.id, name="Queue WF", is_active=True)
        session.add(wf)
        await session.flush()

        exec_ids = []
        for idx in range(4):
            ex = WorkflowExecution(
                workflow_id=wf.id,
                owner_id=user.id,
                status="queued",
                input_json={"message": f"job-{idx}"},
                idempotency_key=f"idem-{idx}",
                total_nodes=1,
                completed_nodes=0,
            )
            session.add(ex)
            await session.flush()
            exec_ids.append(ex.id)
            q = WorkflowJobQueue(session, policy=RetryPolicyConfig(lease_duration_seconds=30.0))
            await q.enqueue_job(workflow_execution_id=ex.id, owner_id=user.id, commit=False)
        await session.commit()

    # Idempotency unique constraint check.
    with pytest.raises(IntegrityError):
        async with pg_db.session_factory() as dup_session:
            dup_session.add(
                WorkflowExecution(
                    workflow_id=wf.id,
                    owner_id=user.id,
                    status="queued",
                    input_json={"message": "dup"},
                    idempotency_key="idem-0",
                    total_nodes=1,
                    completed_nodes=0,
                )
            )
            await dup_session.commit()

    async def claim_worker(worker_id: str) -> str | None:
        async with pg_db.session_factory() as s:
            q = WorkflowJobQueue(s, policy=RetryPolicyConfig(lease_duration_seconds=30.0))
            job = await q.claim_next_job(worker_id=worker_id)
            return str(job.id) if job else None

    claimed = await asyncio.gather(*(claim_worker(f"pg-w-{i}") for i in range(6)))
    non_null = [cid for cid in claimed if cid is not None]
    assert len(non_null) == 4
    assert len(set(non_null)) == 4

    # Simulate an expired lease and verify recovery requeues it without duplicating work.
    async with pg_db.session_factory() as s:
        expired_job = await s.get(WorkflowExecutionJob, uuid_parse(non_null[0]))
        assert expired_job is not None
        expired_job.lease_expires_at = datetime.now(UTC) - timedelta(seconds=10)
        await s.commit()

    async with pg_db.session_factory() as s:
        q = WorkflowJobQueue(
            s, policy=RetryPolicyConfig(lease_duration_seconds=30.0, max_attempts=3)
        )
        requeued, failed = await q.recover_expired_leases()
        assert requeued == 1
        assert failed == 0


async def test_pg_checkpoint_persistence_across_engine_restart(pg_db: DatabaseManager) -> None:
    url = _require_postgres()
    thread_a = f"pg-thread-a-{uuid4().hex}"
    thread_b = f"pg-thread-b-{uuid4().hex}"

    saver = AsyncSQLAlchemyCheckpointSaver(pg_db.session_factory)
    cfg_a = {"configurable": {"thread_id": thread_a, "checkpoint_ns": ""}}
    checkpoint = {
        "v": 1,
        "id": "00000000-0000-0000-0000-000000000001",
        "ts": datetime.now(UTC).isoformat(),
        "channel_values": {"step": "research", "status": "ok"},
        "channel_versions": {"step": "0001.0", "status": "0001.0"},
        "versions_seen": {},
        "pending_sends": [],
    }
    saved_cfg = await saver.aput(cfg_a, checkpoint, {"source": "loop", "step": 1, "writes": {}}, {})
    await saver.aput_writes(saved_cfg, [("out", {"summary": "persisted"})], task_id="task-1")

    # Open a brand new engine and confirm checkpoint + pending writes + thread isolation.
    fresh_db = DatabaseManager(_pg_settings(url))
    try:
        fresh_saver = AsyncSQLAlchemyCheckpointSaver(fresh_db.session_factory)
        loaded_a = await fresh_saver.aget_tuple(cfg_a)
        assert loaded_a is not None
        assert loaded_a.checkpoint["channel_values"]["step"] == "research"
        assert len(loaded_a.pending_writes or []) == 1

        loaded_b = await fresh_saver.aget_tuple(
            {"configurable": {"thread_id": thread_b, "checkpoint_ns": ""}}
        )
        assert loaded_b is None
    finally:
        await fresh_db.dispose()


async def test_pg_concurrent_approval_decisions_and_events(pg_db: DatabaseManager) -> None:
    async with pg_db.session_factory() as session:
        user = User(email="pg-appr@example.com", hashed_password=hash_password("StrongPass123!"))
        session.add(user)
        await session.flush()
        wf = Workflow(owner_id=user.id, name="Approval WF", is_active=True)
        session.add(wf)
        await session.flush()
        ex = WorkflowExecution(
            workflow_id=wf.id,
            owner_id=user.id,
            status="awaiting_approval",
            input_json={"message": "approve me"},
            total_nodes=1,
            completed_nodes=0,
        )
        session.add(ex)
        await session.flush()
        appr = WorkflowExecutionApproval(
            workflow_execution_id=ex.id,
            workflow_id=wf.id,
            owner_id=user.id,
            node_key="approval_1",
            display_name="Security Review",
            instructions="Confirm output before continuing.",
            status="pending",
            context_json={"preview": "ready"},
        )
        session.add(appr)
        await session.commit()
        owner_id, appr_id, exec_id, wf_id = user.id, appr.id, ex.id, wf.id

    async def decide_once() -> str:
        async with pg_db.session_factory() as s:
            svc = ApprovalService(session=s)
            try:
                await svc.approve(
                    owner_id=owner_id,
                    approval_id=appr_id,
                    comment="ok",
                )
                return "ok"
            except Exception as exc:
                return getattr(exc, "code", type(exc).__name__)

    outcomes = await asyncio.gather(decide_once(), decide_once())
    assert "ok" in outcomes

    # Concurrent structured event writes.
    async def write_event(i: int) -> None:
        async with pg_db.session_factory() as s:
            await ExecutionEventRecorder(s).record(
                execution_id=exec_id,
                workflow_id=wf_id,
                owner_id=owner_id,
                event_type="node_completed",
                metadata={"seq": i},
                commit=True,
            )

    await asyncio.gather(*(write_event(i) for i in range(5)))


async def test_pg_vector_cosine_retrieval_and_owner_scoping(pg_db: DatabaseManager) -> None:
    dims = 768
    vec_a = [1.0] + [0.0] * (dims - 1)
    vec_b = [0.0, 1.0] + [0.0] * (dims - 2)

    async with pg_db.session_factory() as session:
        owner = User(email="pg-rag@example.com", hashed_password=hash_password("StrongPass123!"))
        other = User(email="pg-other@example.com", hashed_password=hash_password("StrongPass123!"))
        session.add_all([owner, other])
        await session.flush()

        kb = KnowledgeBase(owner_id=owner.id, name="PG KB")
        session.add(kb)
        await session.flush()
        doc = KnowledgeDocument(
            knowledge_base_id=kb.id,
            owner_id=owner.id,
            original_filename="spec.md",
            display_filename="spec.md",
            mime_type="text/markdown",
            file_size_bytes=128,
            checksum_sha256="a" * 64,
            status="completed",
            chunk_count=2,
            embedding_model="nomic-embed-text",
            embedding_dimensions=dims,
        )
        session.add(doc)
        await session.flush()
        session.add_all(
            [
                DocumentChunk(
                    knowledge_base_id=kb.id,
                    document_id=doc.id,
                    owner_id=owner.id,
                    chunk_index=0,
                    content="Primary match chunk",
                    embedding_model="nomic-embed-text",
                    embedding_dimensions=dims,
                    embedding=vec_a,
                ),
                DocumentChunk(
                    knowledge_base_id=kb.id,
                    document_id=doc.id,
                    owner_id=owner.id,
                    chunk_index=1,
                    content="Orthogonal chunk",
                    embedding_model="nomic-embed-text",
                    embedding_dimensions=dims,
                    embedding=vec_b,
                ),
            ]
        )
        await session.commit()

        repo = PgVectorRetrievalRepository(session)
        hits = await repo.search_chunks(
            owner_id=owner.id,
            knowledge_base_ids=[kb.id],
            query_vector=vec_a,
            embedding_model="nomic-embed-text",
            embedding_dimensions=dims,
            top_k=2,
            similarity_threshold=0.1,
        )
        assert len(hits) == 1
        assert hits[0].text == "Primary match chunk"
        assert hits[0].similarity_score > 0.99

        other_hits = await repo.search_chunks(
            owner_id=other.id,
            knowledge_base_ids=[kb.id],
            query_vector=vec_a,
            embedding_model="nomic-embed-text",
            embedding_dimensions=dims,
            top_k=2,
            similarity_threshold=0.0,
        )
        assert other_hits == []


def uuid_parse(raw: str):
    return uuid4().__class__(raw)


async def test_pg_evaluation_migration_and_cross_owner_fks(pg_db: DatabaseManager) -> None:
    url = _require_postgres()
    cfg = _build_alembic_config(url)

    async with pg_db.session_factory() as session:
        alice = User(email="pg-ev-a@example.com", hashed_password=hash_password("StrongPass123!"))
        bob = User(email="pg-ev-b@example.com", hashed_password=hash_password("StrongPass123!"))
        session.add_all([alice, bob])
        await session.flush()

        ds = EvaluationDataset(owner_id=alice.id, name="PG Eval DS", target_type="agent")
        suite = EvaluationSuite(
            owner_id=alice.id,
            name="PG Eval Suite",
            evaluators_json=[{"evaluator_type": "exact_match"}],
        )
        session.add_all([ds, suite])
        await session.flush()

        case = EvaluationCase(
            dataset_id=ds.id,
            owner_id=alice.id,
            case_key="c1",
            input_message="2+2",
            expected_output="4",
        )
        session.add(case)
        await session.flush()

        run = EvaluationRun(
            owner_id=alice.id,
            dataset_id=ds.id,
            suite_id=suite.id,
            target_type="agent",
            target_id=uuid4(),
            config_snapshot_json={"target": "agent"},
            data_snapshot_json={"cases": []},
            snapshot_meta_json={"schema_version": "1.0"},
            config_hash="a" * 64,
            data_hash="b" * 64,
            status="queued",
        )
        session.add(run)
        await session.flush()

        res = EvaluationCaseResult(
            run_id=run.id,
            case_id=case.id,
            owner_id=alice.id,
            case_key="c1",
            status="passed",
            input_message="2+2",
            overall_score=1.0,
            passed=True,
        )
        job = EvaluationJob(run_id=run.id, owner_id=alice.id, status="queued")
        session.add_all([res, job])
        await session.commit()

        alice_id, bob_id = alice.id, bob.id
        ds_id, suite_id, case_id, run_id = ds.id, suite.id, case.id, run.id

    # Cross-owner composite FK checks on live PostgreSQL 19.
    for bad_factory in (
        lambda: EvaluationCase(dataset_id=ds_id, owner_id=bob_id, case_key="x", input_message="x"),
        lambda: EvaluationRun(
            owner_id=bob_id,
            dataset_id=ds_id,
            target_type="agent",
            target_id=uuid4(),
            config_snapshot_json={},
            data_snapshot_json={},
            snapshot_meta_json={},
            config_hash="a" * 64,
            data_hash="b" * 64,
        ),
        lambda: EvaluationRun(
            owner_id=bob_id,
            suite_id=suite_id,
            target_type="agent",
            target_id=uuid4(),
            config_snapshot_json={},
            data_snapshot_json={},
            snapshot_meta_json={},
            config_hash="a" * 64,
            data_hash="b" * 64,
        ),
        lambda: EvaluationCaseResult(
            run_id=run_id, case_id=case_id, owner_id=bob_id, case_key="x", input_message="x"
        ),
        lambda: EvaluationJob(run_id=run_id, owner_id=bob_id, status="queued"),
    ):
        with pytest.raises(IntegrityError):
            async with pg_db.session_factory() as s:
                s.add(bad_factory())
                await s.commit()

    # Data-safe downgrade preflight blocks when evaluation rows exist.
    with pytest.raises(RuntimeError, match="evaluation_datasets=1"):
        await _alembic_downgrade(cfg, "0008_add_observability_tables")

    # Deleting dataset/suite nulls ONLY dataset_id/suite_id/case_id (PG 15+ ON DELETE SET NULL).
    async with pg_db.engine.begin() as conn:
        await conn.execute(text("DELETE FROM evaluation_datasets WHERE id = :id"), {"id": ds_id})
        await conn.execute(text("DELETE FROM evaluation_suites WHERE id = :id"), {"id": suite_id})
        row = (
            await conn.execute(
                text("SELECT owner_id, dataset_id, suite_id FROM evaluation_runs WHERE id = :id"),
                {"id": run_id},
            )
        ).one()
        assert row.owner_id == alice_id
        assert row.dataset_id is None
        assert row.suite_id is None
        res_case_id = (
            await conn.execute(
                text("SELECT case_id FROM evaluation_case_results WHERE run_id = :id"),
                {"id": run_id},
            )
        ).scalar_one()
        assert res_case_id is None

        # User cascade delete clears all remaining evaluation rows cleanly.
        await conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": alice_id})
        rem = (
            await conn.execute(
                text("SELECT COUNT(*) FROM evaluation_runs WHERE id = :id"),
                {"id": run_id},
            )
        ).scalar_one()
        assert rem == 0

    # Empty evaluation tables allow clean downgrade 0009 -> 0008 -> 0009.
    await _alembic_downgrade(cfg, "0008_add_observability_tables")
    await _alembic_upgrade(cfg, "head")


async def test_pg_concurrent_evaluation_job_claiming(pg_db: DatabaseManager) -> None:
    from app.evaluations.queue import EvaluationJobQueue

    async with pg_db.session_factory() as session:
        user = User(email="pg-evq@example.com", hashed_password=hash_password("StrongPass123!"))
        session.add(user)
        await session.flush()

        for idx in range(3):
            run = EvaluationRun(
                owner_id=user.id,
                target_type="agent",
                target_id=uuid4(),
                config_snapshot_json={},
                data_snapshot_json={"cases": []},
                snapshot_meta_json={},
                config_hash="a" * 64,
                data_hash="b" * 64,
                status="queued",
                idempotency_key=f"pg-eval-q-{idx}",
            )
            session.add(run)
            await session.flush()
            q = EvaluationJobQueue(session, policy=RetryPolicyConfig(lease_duration_seconds=30.0))
            await q.enqueue_job(run_id=run.id, owner_id=user.id, commit=False)
        await session.commit()

    async def claim(worker_id: str) -> str | None:
        async with pg_db.session_factory() as s:
            job = await EvaluationJobQueue(
                s, policy=RetryPolicyConfig(lease_duration_seconds=30.0)
            ).claim_next_job(worker_id=worker_id)
            return str(job.id) if job else None

    claimed = await asyncio.gather(*(claim(f"pg-ev-w-{i}") for i in range(5)))
    non_null = [cid for cid in claimed if cid is not None]
    assert len(non_null) == 3
    assert len(set(non_null)) == 3


async def test_pg_concurrent_last_owner_demotion_preserves_at_least_one_owner(
    pg_db: DatabaseManager,
) -> None:
    """Concurrent attempts to demote the sole owner cannot leave zero owners.

    Two transactions each read owner_count == 1, then both attempt to demote.
    With FOR UPDATE locking on the organization row, only one transaction
    succeeds; the other observes the updated count and raises a 409 conflict.
    """
    async with pg_db.session_factory() as session:
        owner = User(email="pg-lo-a@example.com", hashed_password=hash_password("StrongPass123!"))
        other = User(email="pg-lo-b@example.com", hashed_password=hash_password("StrongPass123!"))
        session.add_all([owner, other])
        await session.commit()
        user_id_a, user_id_b = owner.id, other.id
        org_id = owner.id  # placeholder, will be set below

    # Create the organization via the API so membership is consistent.
    create_app(settings=_pg_settings(str(pg_db.engine.url)))

    async def demote_solo_owner(worker_id: str) -> str:
        """Each worker runs its own transaction against the same live app state."""
        async with pg_db.session_factory() as session:
            svc = OrganizationService(session=session)
            try:
                await svc.update_member_role(
                    org_id=org_id,
                    actor_id=user_id_b,
                    member_id=owner_member_id,
                    new_role="admin",
                )
                return "demoted"
            except Exception as exc:
                return getattr(exc, "code", type(exc).__name__)

    # The org must exist with exactly one owner before concurrency.
    async with pg_db.session_factory() as session:
        svc = OrganizationService(session=session)
        # Register org through service path: create an org owned by user A.
        org, _role = await svc.create_organization(
            creator_id=user_id_a,
            name="PG Last Owner Org",
            slug=f"pg-lo-org-{user_id_a.hex[:8]}",
        )
        org_id = org.id
        # Grant user B member:manage so it can attempt the demotion.
        await svc.add_member(
            org_id=org_id,
            actor_id=user_id_a,
            email="pg-lo-b@example.com",
            role="admin",
        )

    # Resolve the owner's membership row id.
    async with pg_db.session_factory() as session:
        from sqlalchemy import select

        from app.models.organization import OrganizationMember

        res = await session.execute(
            select(OrganizationMember.id).where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.user_id == user_id_a,
            )
        )
        owner_member_id = res.scalar_one()

    outcomes = await asyncio.gather(demote_solo_owner("w1"), demote_solo_owner("w2"))
    demoted_count = sum(1 for o in outcomes if o == "demoted")

    # Neither demotion may succeed: the sole owner cannot be demoted.
    # Both concurrent attempts must be rejected with cannot_remove_last_owner.
    assert demoted_count == 0, outcomes

    # Verify the organization still has exactly one owner.
    async with pg_db.session_factory() as session:
        result = await session.execute(
            text(
                "SELECT COUNT(*) FROM organization_members "
                "WHERE organization_id = :org_id AND role = 'owner'"
            ),
            {"org_id": str(org_id)},
        )
        owner_count = int(result.scalar_one())
    assert owner_count == 1


async def test_pg_concurrent_last_owner_removal_preserves_at_least_one_owner(
    pg_db: DatabaseManager,
) -> None:
    """Concurrent attempts to remove the sole owner cannot leave zero owners."""
    async with pg_db.session_factory() as session:
        owner = User(email="pg-lr-a@example.com", hashed_password=hash_password("StrongPass123!"))
        other = User(email="pg-lr-b@example.com", hashed_password=hash_password("StrongPass123!"))
        session.add_all([owner, other])
        await session.commit()
        user_id_a, user_id_b = owner.id, other.id

    create_app(settings=_pg_settings(str(pg_db.engine.url)))

    async def remove_solo_owner(worker_id: str) -> str:
        async with pg_db.session_factory() as session:
            svc = OrganizationService(session=session)
            try:
                await svc.remove_member(org_id=org_id, actor_id=user_id_b, member_id=user_id_a)
                return "removed"
            except Exception as exc:
                return getattr(exc, "code", type(exc).__name__)

    async with pg_db.session_factory() as session:
        svc = OrganizationService(session=session)
        org, _role = await svc.create_organization(
            creator_id=user_id_a,
            name="PG Last Owner Removal Org",
            slug=f"pg-lr-org-{user_id_a.hex[:8]}",
        )
        org_id = org.id
        await svc.add_member(
            org_id=org_id,
            actor_id=user_id_a,
            email="pg-lr-b@example.com",
            role="admin",
        )

    outcomes = await asyncio.gather(remove_solo_owner("w1"), remove_solo_owner("w2"))
    removed_count = sum(1 for o in outcomes if o == "removed")

    # Neither removal may succeed: the sole owner cannot be removed.
    assert removed_count == 0, outcomes

    async with pg_db.session_factory() as session:
        result = await session.execute(
            text(
                "SELECT COUNT(*) FROM organization_members "
                "WHERE organization_id = :org_id AND role = 'owner'"
            ),
            {"org_id": str(org_id)},
        )
        owner_count = int(result.scalar_one())
    assert owner_count == 1


async def test_pg_concurrent_evaluation_lease_recovery(pg_db: DatabaseManager) -> None:
    from app.evaluations.queue import EvaluationJobQueue

    async with pg_db.session_factory() as session:
        user = User(email="pg-ev-rec@example.com", hashed_password=hash_password("StrongPass123!"))
        session.add(user)
        await session.flush()
        run = EvaluationRun(
            owner_id=user.id,
            target_type="agent",
            target_id=uuid4(),
            config_snapshot_json={},
            data_snapshot_json={"cases": []},
            snapshot_meta_json={},
            config_hash="c" * 64,
            data_hash="d" * 64,
            status="running",
            idempotency_key="pg-eval-rec-1",
        )
        session.add(run)
        await session.flush()
        job = EvaluationJob(
            run_id=run.id,
            owner_id=user.id,
            status="running",
            attempt_count=1,
            max_attempts=3,
            worker_id="dead-worker",
            lease_expires_at=datetime.now(UTC) - timedelta(seconds=10),
        )
        session.add(job)
        await session.commit()
        job_id = job.id

    async def recover() -> tuple[int, int]:
        async with pg_db.session_factory() as s:
            return await EvaluationJobQueue(
                s, policy=RetryPolicyConfig(lease_duration_seconds=30.0, max_attempts=3)
            ).recover_expired_leases()

    results = await asyncio.gather(*(recover() for _ in range(4)))
    total_requeued = sum(r for r, _f in results)
    total_failed = sum(f for _r, f in results)
    assert total_requeued == 1
    assert total_failed == 0

    async with pg_db.session_factory() as s:
        refreshed = await s.get(EvaluationJob, job_id)
        assert refreshed is not None
        assert refreshed.status == "queued"
        assert refreshed.worker_id is None


async def test_pg_audit_log_append_only_trigger_blocks_update_and_delete(
    pg_db: DatabaseManager,
) -> None:
    """UPDATE and DELETE on audit_logs must be rejected at the DB layer."""
    async with pg_db.engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO users (id, email, hashed_password, is_active, created_at, updated_at) "
                "VALUES (:id, :email, :hashed_password, :is_active, :created_at, :updated_at)"
            ),
            {
                "id": uuid4(),
                "email": "pg-audit@example.com",
                "hashed_password": hash_password("StrongPass123!"),
                "is_active": True,
                "created_at": datetime.now(UTC),
                "updated_at": datetime.now(UTC),
            },
        )
        await conn.execute(
            text(
                "INSERT INTO audit_logs (id, organization_id, actor_id, action, resource_type, "
                "resource_id, metadata_json, correlation_id, created_at) "
                "VALUES (:id, NULL, NULL, :action, :resource_type, NULL, NULL, NULL, :created_at)"
            ),
            {
                "id": uuid4(),
                "action": "organization_deleted",
                "resource_type": "organization",
                "created_at": datetime.now(UTC),
            },
        )

    for bad_sql in (
        "UPDATE audit_logs SET action = 'tampered' WHERE action = 'organization_deleted'",
        "DELETE FROM audit_logs WHERE action = 'organization_deleted'",
    ):
        with pytest.raises(DatabaseError):
            async with pg_db.engine.begin() as conn:
                await conn.execute(text(bad_sql))


async def test_pg_composite_owner_scoped_fks_block_cross_owner_rows(pg_db: DatabaseManager) -> None:
    """Composite FKs must reject rows whose (id, owner_id) pair doesn't match the parent."""
    async with pg_db.engine.begin() as conn:
        alice_id = uuid4()
        bob_id = uuid4()
        wf_id = uuid4()
        ex_id = uuid4()
        agent_id = uuid4()
        await conn.execute(
            text(
                "INSERT INTO users (id, email, hashed_password, is_active, created_at, updated_at) "
                "VALUES (:id, :email, :hashed_password, :is_active, :created_at, :updated_at)"
            ),
            [
                {
                    "id": alice_id,
                    "email": "pg-composite-a@example.com",
                    "hashed_password": hash_password("StrongPass123!"),
                    "is_active": True,
                    "created_at": datetime.now(UTC),
                    "updated_at": datetime.now(UTC),
                },
                {
                    "id": bob_id,
                    "email": "pg-composite-b@example.com",
                    "hashed_password": hash_password("StrongPass123!"),
                    "is_active": True,
                    "created_at": datetime.now(UTC),
                    "updated_at": datetime.now(UTC),
                },
            ],
        )
        await conn.execute(
            text(
                "INSERT INTO workflows (id, owner_id, name, is_active, created_at, updated_at) "
                "VALUES (:id, :owner_id, :name, :is_active, :created_at, :updated_at)"
            ),
            {
                "id": wf_id,
                "owner_id": alice_id,
                "name": "Composite WF",
                "is_active": True,
                "created_at": datetime.now(UTC),
                "updated_at": datetime.now(UTC),
            },
        )
        await conn.execute(
            text(
                "INSERT INTO agents (id, owner_id, name, system_prompt, provider, model_name, "
                "is_active, temperature, max_tokens, created_at, updated_at) "
                "VALUES (:id, :owner_id, :name, :system_prompt, :provider, :model_name, "
                ":is_active, :temperature, :max_tokens, :created_at, :updated_at)"
            ),
            {
                "id": agent_id,
                "owner_id": alice_id,
                "name": "Composite Agent",
                "system_prompt": "hi",
                "provider": "ollama",
                "model_name": "phi3:mini",
                "is_active": True,
                "temperature": 0.2,
                "max_tokens": 256,
                "created_at": datetime.now(UTC),
                "updated_at": datetime.now(UTC),
            },
        )
        await conn.execute(
            text(
                "INSERT INTO workflow_executions "
                "(id, workflow_id, owner_id, status, input_json, total_nodes, completed_nodes, "
                "attempt_count, max_attempts, created_at, updated_at) "
                "VALUES (:id, :workflow_id, :owner_id, :status, CAST(:input_json AS json), "
                ":total_nodes, :completed_nodes, :attempt_count, :max_attempts, "
                ":created_at, :updated_at)"
            ),
            {
                "id": ex_id,
                "workflow_id": wf_id,
                "owner_id": alice_id,
                "status": "queued",
                "input_json": '{"message": "x"}',
                "total_nodes": 1,
                "completed_nodes": 0,
                "attempt_count": 0,
                "max_attempts": 3,
                "created_at": datetime.now(UTC),
                "updated_at": datetime.now(UTC),
            },
        )

    async def insert_bad_row(sql: str, params: dict) -> None:
        async with pg_db.engine.begin() as s:
            await s.execute(text(sql), params)

    bad_cases = (
        # workflow_execution whose owner_id != workflow's owner_id.
        (
            "INSERT INTO workflow_executions "
            "(id, workflow_id, owner_id, status, input_json, total_nodes, completed_nodes, "
            "attempt_count, max_attempts, created_at, updated_at) "
            "VALUES (:id, :workflow_id, :owner_id, :status, CAST(:input_json AS json), "
            ":total_nodes, :completed_nodes, :attempt_count, :max_attempts, "
            ":created_at, :updated_at)",
            {
                "id": uuid4(),
                "workflow_id": wf_id,
                "owner_id": bob_id,
                "status": "queued",
                "input_json": '{"message": "x"}',
                "total_nodes": 1,
                "completed_nodes": 0,
                "attempt_count": 0,
                "max_attempts": 3,
                "created_at": datetime.now(UTC),
                "updated_at": datetime.now(UTC),
            },
        ),
        # workflow_step whose owner_id != its execution's owner_id.
        (
            "INSERT INTO workflow_steps "
            "(id, workflow_execution_id, owner_id, node_key, status, started_at) "
            "VALUES (:id, :workflow_execution_id, :owner_id, :node_key, :status, :started_at)",
            {
                "id": uuid4(),
                "workflow_execution_id": ex_id,
                "owner_id": bob_id,
                "node_key": "n1",
                "status": "running",
                "started_at": datetime.now(UTC),
            },
        ),
        # agent execution whose owner_id != its agent's owner_id.
        (
            "INSERT INTO agent_executions "
            "(id, agent_id, owner_id, input_message, model_name, provider, status, created_at) "
            "VALUES (:id, :agent_id, :owner_id, :input_message, :model_name, :provider, "
            ":status, :created_at)",
            {
                "id": uuid4(),
                "agent_id": agent_id,
                "owner_id": bob_id,
                "input_message": "hi",
                "model_name": "phi3:mini",
                "provider": "ollama",
                "status": "pending",
                "created_at": datetime.now(UTC),
            },
        ),
    )
    for sql, params in bad_cases:
        with pytest.raises(IntegrityError):
            await insert_bad_row(sql, params)
