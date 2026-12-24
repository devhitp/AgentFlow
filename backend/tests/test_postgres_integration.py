"""Real PostgreSQL integration tests (skipped ONLY when AGENTFLOW_TEST_DATABASE_URL is unset).

Run against a dedicated isolated PostgreSQL database with pgvector installed:

    $env:AGENTFLOW_TEST_DATABASE_URL="postgresql+asyncpg://agentflow_user:PASS@127.0.0.1:5432/agentflow_test"
    pytest -v -m postgres

Never point AGENTFLOW_TEST_DATABASE_URL at a production database.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.core.config import Settings
from app.core.security import hash_password
from app.db.session import DatabaseManager
from app.knowledge.retrieval import PgVectorRetrievalRepository
from app.models import (
    DocumentChunk,
    KnowledgeBase,
    KnowledgeDocument,
    User,
    Workflow,
    WorkflowExecution,
    WorkflowExecutionApproval,
    WorkflowExecutionJob,
)
from app.services.approval_service import ApprovalService
from app.workflows.checkpointer import AsyncSQLAlchemyCheckpointSaver
from app.workflows.events import ExecutionEventRecorder
from app.workflows.queue import RetryPolicyConfig, WorkflowJobQueue

pytestmark = pytest.mark.postgres

_PG_URL = os.environ.get("AGENTFLOW_TEST_DATABASE_URL", "")
_IS_POSTGRES = _PG_URL.startswith("postgresql+asyncpg://")


def _require_postgres() -> str:
    if not _IS_POSTGRES:
        pytest.skip(
            "Live PostgreSQL integration tests require AGENTFLOW_TEST_DATABASE_URL "
            "starting with postgresql+asyncpg://"
        )
    return _PG_URL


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


@pytest.fixture
async def pg_db() -> AsyncIterator[DatabaseManager]:
    url = _require_postgres()
    backend_dir = Path(__file__).resolve().parent.parent
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)

    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    manager = DatabaseManager(_pg_settings(url))
    try:
        yield manager
    finally:
        await manager.dispose()


async def test_pg_migrations_schema_pgvector_and_downgrade() -> None:
    url = _require_postgres()
    backend_dir = Path(__file__).resolve().parent.parent
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)

    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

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

    command.downgrade(cfg, "0007_add_durable_execution_and_approvals")
    command.upgrade(cfg, "head")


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
