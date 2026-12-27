"""Unit and API tests for Sprint 9 observability, readiness, events, and admin authz."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.core.logging import (
    ConsoleLogFormatter,
    JsonLogFormatter,
    configure_logging,
    log_context,
    redact_text,
    sanitize_log_fields,
)
from app.core.metrics import MetricsRegistry
from app.core.middleware import REQUEST_ID_HEADER, resolve_request_id
from app.core.security import hash_password
from app.db.session import DatabaseManager
from app.main import create_app
from app.models import Base, User, Workflow, WorkflowExecution, WorkflowExecutionEvent
from app.providers.base import ProviderStatus
from app.services.operations_service import WorkerHeartbeatService
from app.workflows.events import ExecutionEventRecorder, sanitize_event_metadata

TEST_JWT_SECRET = "test-only-jwt-secret-key-minimum-32-chars!"


def _make_settings(database_url: str, *, admin_emails: list[str] | None = None) -> Settings:
    return Settings(
        app_name="AgentFlow API",
        app_version="0.9.0",
        environment="test",
        debug=False,
        log_level="INFO",
        cors_origins=["http://localhost:3000"],
        database_url=database_url,
        jwt_secret_key=TEST_JWT_SECRET,
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
        admin_emails=admin_emails or [],
        allow_registration=True,
    )


async def _register_and_login(
    client: AsyncClient, email: str, password: str = "StrongPass123!"
) -> tuple[str, str]:
    reg = await client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert reg.status_code == 201, reg.text
    user_id = reg.json()["id"]
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    return user_id, login.json()["access_token"]


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_resolve_request_id_validates_or_generates() -> None:
    assert resolve_request_id("req-valid_123456") == "req-valid_123456"
    assert resolve_request_id("  abc12345  ") == "abc12345"

    # Too short, invalid chars, or missing -> generated 32-char hex
    for bad in (None, "", "short", "bad id with spaces", "bad;injection!"):
        generated = resolve_request_id(bad)
        assert len(generated) == 32
        assert generated.isalnum()


def test_redact_text_and_sanitize_log_fields() -> None:
    raw = (
        "Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig "
        "postgresql+asyncpg://agentflow:supersecret@127.0.0.1:5432/agentflow "
        "password=my-secret-pass api_key='sk-12345'"
    )
    cleaned = redact_text(raw)
    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
    assert "supersecret" not in cleaned
    assert "my-secret-pass" not in cleaned
    assert "sk-12345" not in cleaned
    assert "[REDACTED]" in cleaned

    fields = sanitize_log_fields(
        {
            "password": "hidden",
            "system_prompt": "secret instructions",
            "response": "model reply",
            "embeddings": [0.1, 0.2],
            "database_url": "postgresql+asyncpg://u:p@localhost/db",
            "node_key": "research",
            "duration_ms": 125,
            "nested": {"token": "abc", "status": "ok"},
        }
    )
    assert fields["password"] == "[REDACTED]"
    assert fields["system_prompt"] == "[REDACTED]"
    assert fields["response"] == "[REDACTED]"
    assert fields["embeddings"] == "[REDACTED]"
    assert fields["database_url"] == "[REDACTED]"
    assert fields["node_key"] == "research"
    assert fields["duration_ms"] == 125
    assert fields["nested"] == {"token": "[REDACTED]", "status": "ok"}


def test_formatters_and_idempotent_configure_logging() -> None:
    record = logging.LogRecord(
        name="agentflow.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Connected with token=secret123",
        args=(),
        exc_info=None,
    )
    with log_context(request_id="req_test_0001", execution_id="exec_0001", worker_id="w1"):
        json_out = JsonLogFormatter().format(record)
        parsed = json.loads(json_out)
        assert parsed["level"] == "INFO"
        assert parsed["request_id"] == "req_test_0001"
        assert parsed["execution_id"] == "exec_0001"
        assert parsed["worker_id"] == "w1"
        assert "secret123" not in parsed["message"]

        console_out = ConsoleLogFormatter().format(record)
        assert "request_id=req_test_0001" in console_out
        assert "secret123" not in console_out

    # Repeated calls must not add duplicate managed handlers.
    root = logging.getLogger()
    before_count = len(root.handlers)
    configure_logging("INFO", log_format="json")
    configure_logging("DEBUG", log_format="console")
    assert len(root.handlers) == before_count


def test_metrics_registry_uses_bounded_labels() -> None:
    registry = MetricsRegistry()
    registry.observe_api_request(method="GET", status_code=200, duration_ms=12.5)
    registry.observe_api_request(method="POST", status_code=500, duration_ms=42.0)
    registry.observe_provider_call(
        provider="ollama", duration_ms=100.0, failed=True, timed_out=True
    )
    registry.inc_queue_retry(2)
    registry.inc_lease_recovery(1)

    snap = registry.snapshot()
    assert snap["api"]["request_count"] == 2
    assert snap["api"]["error_count"] == 1
    assert snap["api"]["status_distribution"] == {"2xx": 1, "5xx": 1}
    assert snap["providers"]["ollama"]["request_count"] == 1
    assert snap["providers"]["ollama"]["error_count"] == 1
    assert snap["providers"]["ollama"]["timeout_count"] == 1
    assert snap["queue_counters"] == {"retries_scheduled": 2, "leases_recovered": 1}

    prom = registry.render_prometheus()
    assert 'agentflow_api_requests_total{method="GET",status="2xx"} 1' in prom
    assert 'agentflow_provider_timeouts_total{provider="ollama"} 1' in prom
    assert "agentflow_queue_retries_total 2" in prom
    assert "user_id" not in prom
    assert "execution_id" not in prom
    assert "workflow_id" not in prom


async def test_health_and_ready_endpoints_and_request_id_propagation(
    async_client: AsyncClient,
) -> None:
    # Liveness at root and /api/v1 with custom valid X-Request-ID
    r1 = await async_client.get("/health", headers={REQUEST_ID_HEADER: "custom_req_12345"})
    assert r1.status_code == 200
    assert r1.headers[REQUEST_ID_HEADER] == "custom_req_12345"

    r2 = await async_client.get("/api/v1/health", headers={REQUEST_ID_HEADER: "bad!"})
    assert r2.status_code == 200
    assert r2.headers[REQUEST_ID_HEADER] != "bad!"
    assert len(r2.headers[REQUEST_ID_HEADER]) == 32

    # Readiness stays 200 ready even when Ollama is disconnected
    r_ready = await async_client.get("/ready")
    assert r_ready.status_code == 200
    body = r_ready.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["schema"]["status"] == "ok"
    assert body["checks"]["pgvector"]["status"] == "not_configured"
    assert body["checks"]["ollama"]["status"] in ("ok", "degraded")

    r_ready_v1 = await async_client.get("/api/v1/ready")
    assert r_ready_v1.status_code == 200
    assert r_ready_v1.json()["status"] == "ready"


async def test_ready_returns_degraded_ollama_without_failing(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    app = create_app(settings=test_settings)
    await app.state.db.dispose()
    app.state.db = db_manager
    app.state.providers["ollama"].check_health = AsyncMock(
        return_value=ProviderStatus(provider="ollama", status="disconnected")
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.get("/ready")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ready"
    assert data["checks"]["ollama"]["status"] == "degraded"
    assert data["checks"]["ollama"]["detail"] == "disconnected"


async def test_event_recorder_sanitizes_truncates_and_cleans_retention(
    db_manager: DatabaseManager,
) -> None:
    oversized = {f"blob_{i}": "x" * 450 for i in range(6)}
    cleaned_large = sanitize_event_metadata(oversized)
    assert cleaned_large is not None
    assert cleaned_large["truncated"] is True
    assert "blob_0" in cleaned_large["original_keys"]

    async for session in db_manager.session():
        user = User(email="ev@example.com", hashed_password=hash_password("StrongPass123!"))
        session.add(user)
        await session.flush()
        wf = Workflow(owner_id=user.id, name="Event WF", is_active=True)
        session.add(wf)
        await session.flush()
        ex = WorkflowExecution(
            workflow_id=wf.id,
            owner_id=user.id,
            status="queued",
            input_json={"message": "hi"},
            total_nodes=1,
            completed_nodes=0,
        )
        session.add(ex)
        await session.commit()

        recorder = ExecutionEventRecorder(session)
        with log_context(request_id="corr_ev_0001"):
            await recorder.record(
                execution_id=ex.id,
                workflow_id=wf.id,
                owner_id=user.id,
                event_type="execution_queued",
                metadata={"prompt": "secret", "node_key": "start"},
                commit=True,
            )

        ev = (await session.execute(select(WorkflowExecutionEvent))).scalar_one()
        assert ev.correlation_id == "corr_ev_0001"
        assert ev.metadata_json == {"prompt": "[REDACTED]", "node_key": "start"}

        # Age the event and verify retention cleanup deletes it.
        ev.created_at = datetime.now(UTC) - timedelta(days=45)
        await session.commit()
        deleted = await recorder.cleanup_expired_events(retention_days=30)
        assert deleted == 1


async def test_worker_heartbeat_registration_and_stale_detection(
    db_manager: DatabaseManager,
) -> None:
    async for session in db_manager.session():
        svc = WorkerHeartbeatService(session)
        await svc.register_worker(worker_id="w-fresh", concurrency=2)
        await svc.register_worker(worker_id="w-stale", concurrency=1)
        await svc.beat(worker_id="w-fresh", status="busy", inc_processed=3)

        # Backdate w-stale heartbeat to simulate crash.
        from app.models.worker_heartbeat import WorkerHeartbeat

        stale_row = await session.get(WorkerHeartbeat, "w-stale")
        assert stale_row is not None
        stale_row.last_heartbeat_at = datetime.now(UTC) - timedelta(seconds=120)
        await session.commit()

        workers = await svc.list_workers(stale_after_seconds=45.0)
        by_id = {w["worker_id"]: w for w in workers}
        assert by_id["w-fresh"]["status"] == "busy"
        assert by_id["w-fresh"]["is_stale"] is False
        assert by_id["w-fresh"]["processed_jobs"] == 3
        assert by_id["w-stale"]["status"] == "stale"
        assert by_id["w-stale"]["is_stale"] is True


@pytest.mark.asyncio
async def test_operations_api_owner_scoping_and_admin_authorization(tmp_path) -> None:
    db_file = tmp_path / "ops_authz.db"
    settings = _make_settings(
        f"sqlite+aiosqlite:///{db_file.as_posix()}",
    )
    manager = DatabaseManager(settings)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app(settings=settings)
    await app.state.db.dispose()
    app.state.db = manager

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            alice_id, alice_tok = await _register_and_login(client, "alice@example.com")
            _bob_id, bob_tok = await _register_and_login(client, "bob@example.com")
            _admin_id, admin_tok = await _register_and_login(client, "admin@example.com")
            async with manager.session_factory() as session:
                admin_user = await session.get(User, uuid_from(_admin_id))
                admin_user.is_admin = True
                await session.commit()

            # Seed an execution and event owned by Alice.
            async with manager.session_factory() as session:
                wf = Workflow(owner_id=uuid_from(alice_id), name="Alice WF", is_active=True)
                session.add(wf)
                await session.flush()
                ex = WorkflowExecution(
                    workflow_id=wf.id,
                    owner_id=uuid_from(alice_id),
                    status="succeeded",
                    input_json={"message": "hello"},
                    total_nodes=1,
                    completed_nodes=1,
                    duration_ms=250,
                )
                session.add(ex)
                await session.flush()
                await ExecutionEventRecorder(session).record(
                    execution_id=ex.id,
                    workflow_id=wf.id,
                    owner_id=uuid_from(alice_id),
                    event_type="execution_succeeded",
                    metadata={"duration_ms": 250},
                    commit=True,
                )
                alice_exec_id = str(ex.id)

            # Owner can read own execution events; other user gets uniform 404.
            ok_ev = await client.get(
                f"/api/v1/workflow-executions/{alice_exec_id}/events",
                headers=_auth_header(alice_tok),
            )
            assert ok_ev.status_code == 200
            assert ok_ev.json()["total"] == 1

            cross_ev = await client.get(
                f"/api/v1/workflow-executions/{alice_exec_id}/events",
                headers=_auth_header(bob_tok),
            )
            assert cross_ev.status_code == 404

            # Non-admin overview omits global_queue and workers.
            bob_overview = await client.get(
                "/api/v1/operations/overview",
                headers=_auth_header(bob_tok),
            )
            assert bob_overview.status_code == 200
            bob_data = bob_overview.json()
            assert bob_data["scope"] == "owner"
            assert bob_data["is_admin"] is False
            assert "global_queue" not in bob_data
            assert "workers" not in bob_data

            # Non-admin gets 403 on all admin-only endpoints and global event scope.
            for path in (
                "/api/v1/operations/queue",
                "/api/v1/operations/workers",
                "/api/v1/operations/metrics",
                "/api/v1/operations/events?scope=global",
            ):
                resp = await client.get(path, headers=_auth_header(bob_tok))
                assert resp.status_code == 403, f"Expected 403 for {path}, got {resp.status_code}"

            # Admin (via AGENTFLOW_ADMIN_EMAILS) receives global overview + metrics + Prometheus.
            admin_overview = await client.get(
                "/api/v1/operations/overview",
                headers=_auth_header(admin_tok),
            )
            assert admin_overview.status_code == 200
            admin_data = admin_overview.json()
            assert admin_data["scope"] == "admin"
            assert "global_queue" in admin_data
            assert "workers" in admin_data

            admin_events = await client.get(
                "/api/v1/operations/events?scope=global",
                headers=_auth_header(admin_tok),
            )
            assert admin_events.status_code == 200
            assert admin_events.json()["total"] == 1

            metrics_json = await client.get(
                "/api/v1/operations/metrics",
                headers=_auth_header(admin_tok),
            )
            assert metrics_json.status_code == 200
            m_data = metrics_json.json()
            assert "api" in m_data
            assert "queue" in m_data
            assert "workflows" in m_data
            assert "database_pool" in m_data

            metrics_prom = await client.get(
                "/api/v1/operations/metrics?format=prometheus",
                headers=_auth_header(admin_tok),
            )
            assert metrics_prom.status_code == 200
            assert "agentflow_api_requests_total" in metrics_prom.text
            assert alice_id not in metrics_prom.text
    finally:
        await manager.dispose()


def uuid_from(raw: str):
    return uuid4().__class__(raw)
