"""End-to-end tests for isolated execution, runner, queue, worker, APIs, compare, and metrics."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.metrics import MetricsRegistry
from app.db.session import DatabaseManager
from app.evaluations.queue import EvaluationJobQueue
from app.main import create_app
from app.models import (
    AgentExecution,
    AgentExecutionToolCall,
    Base,
    EvaluationJob,
    EvaluationRun,
    WorkflowExecution,
    WorkflowExecutionJob,
)
from app.providers.base import ChatGenerationRequest, ChatGenerationResult, ProviderStatus
from app.worker import WorkflowWorker
from app.workflows.queue import RetryPolicyConfig

TEST_JWT_SECRET = "test-only-jwt-secret-key-minimum-32-chars!"


@dataclass
class _StubProvider:
    default_reply: str = "42"
    reply_map: dict[str, str] | None = None
    fail_on: str | None = None

    async def check_health(self) -> ProviderStatus:
        return ProviderStatus(provider="ollama", status="connected", version="0.40.25")

    async def list_models(self):
        return []

    async def is_model_available(self, model_name: str) -> bool:
        return True

    async def generate_chat(self, request: ChatGenerationRequest) -> ChatGenerationResult:
        user_msg = request.resolved_messages()[-1].content
        if self.fail_on and self.fail_on in user_msg:
            raise RuntimeError("simulated provider failure")
        reply = self.default_reply
        if self.reply_map:
            for key, val in self.reply_map.items():
                if key in user_msg:
                    reply = val
                    break
        return ChatGenerationResult(
            response=reply,
            model_name=request.model,
            prompt_tokens=15,
            completion_tokens=5,
            total_duration_ms=25,
        )

    async def close(self) -> None:
        return None


def _make_settings(db_url: str) -> Settings:
    return Settings(
        app_name="AgentFlow API",
        app_version="0.10.0",
        environment="test",
        debug=False,
        log_level="WARNING",
        database_url=db_url,
        jwt_secret_key=TEST_JWT_SECRET,
        eval_case_concurrency=2,
        worker_lease_duration_seconds=30.0,
        worker_max_attempts=2,
        worker_retry_base_seconds=0.1,
        allow_registration=True,
    )


async def _signup(client: AsyncClient, email: str) -> tuple[str, str]:
    r = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "StrongPassword123!"}
    )
    assert r.status_code == 201, r.text
    login = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": "StrongPassword123!"}
    )
    assert login.status_code == 200, login.text
    return r.json()["id"], login.json()["access_token"]


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_evaluations_api_isolation_worker_compare_and_sqlite_delete(tmp_path: Path) -> None:
    db_file = tmp_path / "eval_e2e.db"
    settings = _make_settings(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    manager = DatabaseManager(settings)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    provider = _StubProvider(reply_map={"6*7": "42", "2+2": "4", "boom": "bad"}, fail_on="boom")
    app = create_app(settings=settings, providers={"ollama": provider})
    await app.state.db.dispose()
    app.state.db = manager

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            _alice_id, alice_tok = await _signup(client, "alice@example.com")
            _bob_id, bob_tok = await _signup(client, "bob@example.com")

            # List evaluators metadata
            evs = await client.get("/api/v1/evaluations/evaluators", headers=_hdr(alice_tok))
            assert evs.status_code == 200
            assert evs.json()["total"] >= 13

            # Create agent
            agent = (
                await client.post(
                    "/api/v1/agents",
                    headers=_hdr(alice_tok),
                    json={
                        "name": "Math Agent",
                        "system_prompt": "Be concise.",
                        "provider": "ollama",
                        "model_name": "phi3:mini",
                        "temperature": 0.0,
                        "max_tokens": 128,
                    },
                )
            ).json()

            # Create dataset with inline cases + verify CRUD
            ds_resp = await client.post(
                "/api/v1/evaluations/datasets",
                headers=_hdr(alice_tok),
                json={
                    "name": "Math V1",
                    "tags": ["Math", "math"],
                    "cases": [
                        {
                            "case_key": "c1",
                            "category": "arith",
                            "input_message": "What is 6*7?",
                            "expected_output": "42",
                        },
                        {
                            "case_key": "c2",
                            "category": "arith",
                            "input_message": "What is 2+2?",
                            "expected_output": "4",
                        },
                    ],
                },
            )
            assert ds_resp.status_code == 201, ds_resp.text
            ds_id = ds_resp.json()["id"]
            assert ds_resp.json()["tags_json"] == ["math"]
            assert ds_resp.json()["case_count"] == 2

            # Cross-owner access returns uniform 404
            assert (
                await client.get(f"/api/v1/evaluations/datasets/{ds_id}", headers=_hdr(bob_tok))
            ).status_code == 404

            # Create suite + test merged-state partial judge validation
            suite_resp = await client.post(
                "/api/v1/evaluations/suites",
                headers=_hdr(alice_tok),
                json={
                    "name": "Exact Suite",
                    "evaluators": [{"evaluator_type": "exact_match", "weight": 1.0}],
                },
            )
            assert suite_resp.status_code == 201, suite_resp.text
            suite_id = suite_resp.json()["id"]

            # Partial unpaired judge update must fail cleanly with 422
            bad_patch = await client.patch(
                f"/api/v1/evaluations/suites/{suite_id}",
                headers=_hdr(alice_tok),
                json={"judge_provider": "ollama"},
            )
            assert bad_patch.status_code == 422

            # Submit baseline run with Idempotency-Key -> 202
            run_resp = await client.post(
                "/api/v1/evaluations/runs",
                headers={**_hdr(alice_tok), "Idempotency-Key": "eval-baseline-001"},
                json={
                    "target_type": "agent",
                    "target_id": agent["id"],
                    "dataset_id": ds_id,
                    "suite_id": suite_id,
                    "label": "baseline",
                },
            )
            assert run_resp.status_code == 202, run_resp.text
            base_run_id = run_resp.json()["id"]
            assert run_resp.json()["status"] == "queued"

            # Duplicate idempotency key returns same run
            dup_resp = await client.post(
                "/api/v1/evaluations/runs",
                headers={**_hdr(alice_tok), "Idempotency-Key": "eval-baseline-001"},
                json={
                    "target_type": "agent",
                    "target_id": agent["id"],
                    "dataset_id": ds_id,
                    "suite_id": suite_id,
                },
            )
            assert dup_resp.status_code == 202
            assert dup_resp.json()["id"] == base_run_id

            # Inspect job ownership
            job_ok = await client.get(
                f"/api/v1/evaluations/runs/{base_run_id}/job", headers=_hdr(alice_tok)
            )
            assert job_ok.status_code == 200
            assert job_ok.json()["status"] == "queued"
            assert (
                await client.get(
                    f"/api/v1/evaluations/runs/{base_run_id}/job", headers=_hdr(bob_tok)
                )
            ).status_code == 404

            # Execute baseline run via real WorkflowWorker.run_once()
            worker = WorkflowWorker(
                settings=settings,
                db_manager=manager,
                providers={"ollama": provider},
                worker_id="eval-worker-1",
            )
            assert await worker.run_once() is True

            base_done = (
                await client.get(f"/api/v1/evaluations/runs/{base_run_id}", headers=_hdr(alice_tok))
            ).json()
            assert base_done["status"] == "succeeded"
            assert base_done["passed_cases"] == 2
            assert base_done["failed_cases"] == 0
            assert base_done["summary_metrics_json"]["pass_rate"] == 1.0

            # CRITICAL ISOLATION CHECK: 0 rows in normal execution tables!
            async with manager.session_factory() as s:
                assert (
                    await s.execute(select(func.count()).select_from(AgentExecution))
                ).scalar_one() == 0
                assert (
                    await s.execute(select(func.count()).select_from(AgentExecutionToolCall))
                ).scalar_one() == 0
                assert (
                    await s.execute(select(func.count()).select_from(WorkflowExecution))
                ).scalar_one() == 0
                assert (
                    await s.execute(select(func.count()).select_from(WorkflowExecutionJob))
                ).scalar_one() == 0

            # Submit candidate run with a regression ("6*7" -> "WRONG")
            provider.reply_map = {"6*7": "WRONG", "2+2": "4"}
            cand_resp = await client.post(
                "/api/v1/evaluations/runs",
                headers=_hdr(alice_tok),
                json={
                    "target_type": "agent",
                    "target_id": agent["id"],
                    "dataset_id": ds_id,
                    "suite_id": suite_id,
                    "label": "candidate",
                },
            )
            assert cand_resp.status_code == 202
            cand_run_id = cand_resp.json()["id"]
            assert await worker.run_once() is True

            cand_done = (
                await client.get(f"/api/v1/evaluations/runs/{cand_run_id}", headers=_hdr(alice_tok))
            ).json()
            assert cand_done["status"] == "failed"  # NEVER succeeded when a case failed!
            assert cand_done["passed_cases"] == 1
            assert cand_done["failed_cases"] == 1

            # Compare baseline vs candidate -> detects regression cleanly
            cmp_resp = await client.post(
                "/api/v1/evaluations/compare",
                headers=_hdr(alice_tok),
                json={"baseline_run_id": base_run_id, "candidate_run_id": cand_run_id},
            )
            assert cmp_resp.status_code == 200
            cmp_data = cmp_resp.json()
            assert cmp_data["compatible"] is True
            assert cmp_data["verdict"] == "regressed"
            assert cmp_data["counts"]["regressed"] == 1
            assert cmp_data["deltas"]["pass_rate"] == -0.5
            assert any("statistical significance" in w.lower() for w in cmp_data["warnings"])

            # Cross-owner compare returns 404
            assert (
                await client.post(
                    "/api/v1/evaluations/compare",
                    headers=_hdr(bob_tok),
                    json={"baseline_run_id": base_run_id, "candidate_run_id": cand_run_id},
                )
            ).status_code == 404

            # Cancel a queued run
            cancel_sub = await client.post(
                "/api/v1/evaluations/runs",
                headers=_hdr(alice_tok),
                json={
                    "target_type": "agent",
                    "target_id": agent["id"],
                    "dataset_id": ds_id,
                    "suite_id": suite_id,
                },
            )
            cancel_id = cancel_sub.json()["id"]
            cancelled = await client.post(
                f"/api/v1/evaluations/runs/{cancel_id}/cancel", headers=_hdr(alice_tok)
            )
            assert cancelled.status_code == 200
            assert cancelled.json()["status"] == "cancelled"
            assert await worker.run_once() is False  # Cancelled job is not claimed!

            # Deleting dataset & suite on SQLite detaches nullable FKs and preserves run history!
            assert (
                await client.delete(
                    f"/api/v1/evaluations/datasets/{ds_id}", headers=_hdr(alice_tok)
                )
            ).status_code == 204
            assert (
                await client.delete(
                    f"/api/v1/evaluations/suites/{suite_id}", headers=_hdr(alice_tok)
                )
            ).status_code == 204
            preserved = (
                await client.get(f"/api/v1/evaluations/runs/{base_run_id}", headers=_hdr(alice_tok))
            ).json()
            assert preserved["dataset_id"] is None
            assert preserved["suite_id"] is None
            assert preserved["passed_cases"] == 2
            res_list = (
                await client.get(
                    f"/api/v1/evaluations/runs/{base_run_id}/results", headers=_hdr(alice_tok)
                )
            ).json()
            assert res_list["total"] == 2
            assert all(item["case_id"] is None for item in res_list["items"])

            # Still zero rows in normal execution tables!
            async with manager.session_factory() as s:
                assert (
                    await s.execute(select(func.count()).select_from(AgentExecution))
                ).scalar_one() == 0
    finally:
        await manager.dispose()


async def test_evaluation_queue_leases_retries_and_metrics_cardinality(tmp_path: Path) -> None:
    db_file = tmp_path / "eval_queue.db"
    settings = _make_settings(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    manager = DatabaseManager(settings)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    try:
        from app.core.security import hash_password
        from app.models import User

        async with manager.session_factory() as s:
            u = User(email="q@example.com", hashed_password=hash_password("StrongPass123!"))
            s.add(u)
            await s.flush()
            run = EvaluationRun(
                owner_id=u.id,
                target_type="agent",
                target_id=UUID("00000000-0000-0000-0000-000000000001"),
                config_snapshot_json={},
                data_snapshot_json={"cases": []},
                snapshot_meta_json={},
                config_hash="a" * 64,
                data_hash="b" * 64,
                status="queued",
            )
            s.add(run)
            await s.flush()
            q = EvaluationJobQueue(
                s,
                policy=RetryPolicyConfig(
                    lease_duration_seconds=30.0, max_attempts=2, retry_base_seconds=0.05
                ),
            )
            job = await q.enqueue_job(run_id=run.id, owner_id=u.id, max_attempts=2, commit=True)
            job_id = job.id

        # Claim once -> second claim returns None
        async with manager.session_factory() as s:
            q = EvaluationJobQueue(
                s, policy=RetryPolicyConfig(lease_duration_seconds=30.0, max_attempts=2)
            )
            claimed = await q.claim_next_job(worker_id="w1")
            assert claimed is not None and claimed.id == job_id
            assert await q.claim_next_job(worker_id="w2") is None

        # Expired lease recovers -> attempt 1 < 2 -> requeued
        async with manager.session_factory() as s:
            j = await s.get(EvaluationJob, job_id)
            assert j is not None
            j.lease_expires_at = datetime.now(UTC) - timedelta(seconds=5)
            await s.commit()
        async with manager.session_factory() as s:
            requeued, failed = await EvaluationJobQueue(
                s, policy=RetryPolicyConfig(retry_base_seconds=0.05)
            ).recover_expired_leases()
            assert (requeued, failed) == (1, 0)

        # Make immediately available, claim attempt 2, expire -> permanently failed
        async with manager.session_factory() as s:
            j = await s.get(EvaluationJob, job_id)
            assert j is not None
            j.available_at = datetime.now(UTC) - timedelta(seconds=1)
            await s.commit()
        async with manager.session_factory() as s:
            q = EvaluationJobQueue(
                s, policy=RetryPolicyConfig(lease_duration_seconds=30.0, max_attempts=2)
            )
            claimed2 = await q.claim_next_job(worker_id="w2")
            assert claimed2 is not None and claimed2.attempt_count == 2
            claimed2.lease_expires_at = datetime.now(UTC) - timedelta(seconds=5)
            await s.commit()
        async with manager.session_factory() as s:
            requeued2, failed2 = await EvaluationJobQueue(s).recover_expired_leases()
            assert (requeued2, failed2) == (0, 1)

        # Bounded-cardinality evaluation metrics check (no IDs in labels)
        m = MetricsRegistry()
        m.observe_eval_run(status="succeeded", duration_ms=120.0)
        m.observe_eval_case(status="passed")
        m.inc_eval_judge_error()
        prom = m.render_prometheus()
        assert 'agentflow_eval_runs_total{status="succeeded"} 1' in prom
        assert 'agentflow_eval_cases_total{status="passed"} 1' in prom
        assert "agentflow_eval_judge_errors_total 1" in prom
        assert "user_id" not in prom
        assert "dataset_id" not in prom
    finally:
        await manager.dispose()
