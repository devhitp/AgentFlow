"""Tests for Sprint 8 durable queue, checkpointing, crash recovery, HITL approvals, and cancel."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from app.models import (
    LangGraphCheckpoint,
    WorkflowExecution,
    WorkflowExecutionApproval,
    WorkflowExecutionJob,
)
from app.providers.base import (
    ChatGenerationRequest,
    ChatGenerationResult,
    InstalledModel,
    ProviderStatus,
    ProviderTimeoutError,
)
from app.worker import WorkflowWorker
from app.workflows.checkpointer import AsyncSQLAlchemyCheckpointSaver
from app.workflows.queue import RetryPolicyConfig, WorkflowJobQueue, compute_backoff_seconds


class ScriptedProvider:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[str] = []

    async def check_health(self) -> ProviderStatus:
        return ProviderStatus(provider="ollama", status="connected", version="0.40.25")

    async def list_models(self) -> list[InstalledModel]:
        return [InstalledModel(name="mock-durable:latest")]

    async def is_model_available(self, model_name: str) -> bool:
        return True

    async def generate_chat(self, request: ChatGenerationRequest) -> ChatGenerationResult:
        prompt = request.resolved_messages()[-1].content
        self.calls.append(prompt)
        outcome = await self._handler(prompt, len(self.calls))
        if isinstance(outcome, BaseException):
            raise outcome
        return ChatGenerationResult(
            response=outcome,
            model_name=request.model,
            prompt_tokens=8,
            completion_tokens=4,
            total_duration_ms=10,
        )

    async def close(self) -> None:
        return None


async def _register_login(c: AsyncClient, email: str) -> tuple[str, dict[str, str]]:
    reg = await c.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201
    tok = (
        await c.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    return reg.json()["id"], {"Authorization": f"Bearer {tok}"}


async def _create_agent(c: AsyncClient, headers: dict[str, str], name: str) -> str:
    resp = await c.post(
        "/api/v1/agents",
        headers=headers,
        json={
            "name": name,
            "system_prompt": f"You are {name}.",
            "provider": "ollama",
            "model_name": "mock-durable:latest",
        },
    )
    assert resp.status_code == 201
    return resp.json()["id"]


async def _make_app(settings: Settings, db_manager: DatabaseManager, provider: ScriptedProvider):
    app = create_app(settings=settings, providers={"ollama": provider})
    await app.state.db.dispose()
    app.state.db = db_manager
    return app


def test_exponential_backoff_is_bounded() -> None:
    assert compute_backoff_seconds(1, base_seconds=2.0, max_seconds=10.0) == 2.0
    assert compute_backoff_seconds(2, base_seconds=2.0, max_seconds=10.0) == 4.0
    assert compute_backoff_seconds(3, base_seconds=2.0, max_seconds=10.0) == 8.0
    assert compute_backoff_seconds(4, base_seconds=2.0, max_seconds=10.0) == 10.0


async def test_async_enqueue_idempotency_and_multi_worker_contention(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    provider = ScriptedProvider(lambda p, _i: asyncio.sleep(0, result=f"OK:{p}"))
    app = await _make_app(test_settings, db_manager, provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        _, h = await _register_login(c, "idemp@example.com")
        a1 = await _create_agent(c, h, "A1")
        wf_id = (
            await c.post(
                "/api/v1/workflows",
                headers=h,
                json={
                    "name": "Async WF",
                    "nodes": [
                        {"key": "start", "type": "start"},
                        {"key": "s1", "type": "agent", "agent_id": a1},
                        {"key": "end", "type": "end"},
                    ],
                    "edges": [
                        {"source": "start", "target": "s1"},
                        {"source": "s1", "target": "end"},
                    ],
                },
            )
        ).json()["id"]

        # Duplicate idempotency key returns the exact same execution & creates only one job.
        r1 = await c.post(
            f"/api/v1/workflows/{wf_id}/run",
            headers={**h, "Idempotency-Key": "req-abc-123"},
            json={"message": "Hello async"},
        )
        r2 = await c.post(
            f"/api/v1/workflows/{wf_id}/run",
            headers={**h, "Idempotency-Key": "req-abc-123"},
            json={"message": "Hello async"},
        )
        assert r1.status_code == 202
        assert r2.status_code == 202
        assert r1.json()["id"] == r2.json()["id"]
        assert r1.json()["status"] == "queued"
        assert r1.json()["checkpoint_thread_id"] == r1.json()["id"]
        assert provider.calls == []  # API did NOT run LangGraph synchronously!

        async for session in db_manager.session():
            jobs = (await session.execute(select(WorkflowExecutionJob))).scalars().all()
            assert len(jobs) == 1

        # Two workers compete for the same single job -> exactly one claims and executes it.
        w1 = WorkflowWorker(
            settings=test_settings,
            db_manager=db_manager,
            providers={"ollama": provider},
            worker_id="w1",
        )
        w2 = WorkflowWorker(
            settings=test_settings,
            db_manager=db_manager,
            providers={"ollama": provider},
            worker_id="w2",
        )
        try:
            res1, res2 = await asyncio.gather(w1.run_once(), w2.run_once())
            assert sorted([res1, res2]) == [False, True]
        finally:
            await w1.close()
            await w2.close()

        assert len(provider.calls) == 1
        done = await c.get(f"/api/v1/workflow-executions/{r1.json()['id']}", headers=h)
        assert done.json()["status"] == "succeeded"


async def test_lease_expiration_recovery_and_retry_exhaustion(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    policy = RetryPolicyConfig(
        lease_duration_seconds=5.0,
        max_attempts=2,
        retry_base_seconds=0.01,
        retry_max_seconds=0.05,
    )
    settings = test_settings.model_copy(update={"worker_max_attempts": 2})
    provider = ScriptedProvider(lambda p, _i: asyncio.sleep(0, result="done"))
    app = await _make_app(settings, db_manager, provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        _, h = await _register_login(c, "lease@example.com")
        a1 = await _create_agent(c, h, "A1")
        wf_id = (
            await c.post(
                "/api/v1/workflows",
                headers=h,
                json={
                    "name": "Lease WF",
                    "nodes": [
                        {"key": "start", "type": "start"},
                        {"key": "s1", "type": "agent", "agent_id": a1},
                        {"key": "end", "type": "end"},
                    ],
                    "edges": [
                        {"source": "start", "target": "s1"},
                        {"source": "s1", "target": "end"},
                    ],
                },
            )
        ).json()["id"]
        await c.post(f"/api/v1/workflows/{wf_id}/run", headers=h, json={"message": "Go"})

    # Simulate worker A claiming job and crashing (lease expired in the past).
    async for session in db_manager.session():
        queue = WorkflowJobQueue(session, policy=policy)
        job = await queue.claim_next_job(worker_id="crashed-worker")
        assert job is not None
        assert job.attempt_count == 1
        job.status = "running"
        job.lease_expires_at = datetime.now(UTC) - timedelta(seconds=30)
        await session.commit()

        requeued, failed = await queue.recover_expired_leases()
        assert (requeued, failed) == (1, 0)

        # Wait past tiny backoff and simulate attempt 2 expiring -> exhausted.
        await asyncio.sleep(0.05)
        job2 = await queue.claim_next_job(worker_id="crashed-worker-2")
        assert job2 is not None
        assert job2.attempt_count == 2
        job2.status = "running"
        job2.lease_expires_at = datetime.now(UTC) - timedelta(seconds=30)
        await session.commit()

        requeued2, failed2 = await queue.recover_expired_leases()
        assert (requeued2, failed2) == (0, 1)


async def test_human_approval_interrupt_resume_reject_and_ownership(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    async def handler(prompt: str, idx: int) -> str:
        return f"STEP{idx}:{prompt}"

    provider = ScriptedProvider(handler)
    app = await _make_app(test_settings, db_manager, provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        _, alice = await _register_login(c, "hitl-alice@example.com")
        _, bob = await _register_login(c, "hitl-bob@example.com")
        a1 = await _create_agent(c, alice, "Draft Agent")
        a2 = await _create_agent(c, alice, "Publish Agent")

        wf_id = (
            await c.post(
                "/api/v1/workflows",
                headers=alice,
                json={
                    "name": "HITL Pipeline",
                    "nodes": [
                        {"key": "start", "type": "start"},
                        {
                            "key": "draft",
                            "type": "agent",
                            "agent_id": a1,
                            "config": {"prompt_template": "Draft: {{input.message}}"},
                        },
                        {
                            "key": "gate1",
                            "type": "approval",
                            "config": {
                                "display_name": "Manager Review",
                                "instructions": "Verify draft accuracy.",
                                "context_template": "Review: {{steps.draft.output}}",
                            },
                        },
                        {
                            "key": "gate2",
                            "type": "approval",
                            "config": {
                                "display_name": "Final Signoff",
                                "instructions": "Confirm publish.",
                            },
                        },
                        {
                            "key": "publish",
                            "type": "agent",
                            "agent_id": a2,
                            "config": {"prompt_template": "Publish: {{steps.draft.output}}"},
                        },
                        {"key": "end", "type": "end"},
                    ],
                    "edges": [
                        {"source": "start", "target": "draft"},
                        {"source": "draft", "target": "gate1"},
                        {"source": "gate1", "target": "gate2"},
                        {"source": "gate2", "target": "publish"},
                        {"source": "publish", "target": "end"},
                    ],
                },
            )
        ).json()["id"]

        enq = await c.post(
            f"/api/v1/workflows/{wf_id}/run",
            headers=alice,
            json={"message": "Launch notes"},
        )
        assert enq.status_code == 202
        exec_id = enq.json()["id"]

        # Worker executes draft -> hits real LangGraph interrupt at gate1 -> releases worker!
        worker = WorkflowWorker(
            settings=test_settings,
            db_manager=db_manager,
            providers={"ollama": provider},
        )
        try:
            assert await worker.run_once() is True

            paused = (await c.get(f"/api/v1/workflow-executions/{exec_id}", headers=alice)).json()
            assert paused["status"] == "awaiting_approval"
            assert paused["current_node_key"] == "gate1"
            assert paused["pending_approval_id"] is not None
            assert len(provider.calls) == 1  # publish did NOT run yet!

            # Checkpoints were actually persisted in DB under execution's thread_id.
            async for session in db_manager.session():
                cps = (
                    (
                        await session.execute(
                            select(LangGraphCheckpoint).where(
                                LangGraphCheckpoint.thread_id == exec_id
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                assert len(cps) >= 1

            # Approval inbox is owner-scoped.
            bob_list = await c.get("/api/v1/approvals", headers=bob)
            assert bob_list.status_code == 200
            assert bob_list.json()["total"] == 0

            alice_list = await c.get("/api/v1/approvals?status=pending", headers=alice)
            assert alice_list.json()["total"] == 1
            ap1_id = alice_list.json()["items"][0]["id"]
            assert (
                "STEP1:Draft: Launch notes"
                in (alice_list.json()["items"][0]["context_json"]["context"])
            )

            # Bob gets 404 attempting to read/approve/reject Alice's approval.
            assert (await c.get(f"/api/v1/approvals/{ap1_id}", headers=bob)).status_code == 404
            assert (
                await c.post(f"/api/v1/approvals/{ap1_id}/approve", headers=bob)
            ).status_code == 404
            assert (
                await c.post(f"/api/v1/approvals/{ap1_id}/reject", headers=bob)
            ).status_code == 404

            # Alice approves gate1 twice (idempotent: only ONE resume job enqueued!).
            app_res1 = await c.post(
                f"/api/v1/approvals/{ap1_id}/approve",
                headers=alice,
                json={"comment": "Looks great"},
            )
            app_res2 = await c.post(
                f"/api/v1/approvals/{ap1_id}/approve",
                headers=alice,
                json={"comment": "Duplicate click"},
            )
            assert app_res1.status_code == 200
            assert app_res2.status_code == 200
            assert app_res1.json()["status"] == "approved"

            # Rejecting an already-approved item returns 409.
            assert (
                await c.post(f"/api/v1/approvals/{ap1_id}/reject", headers=alice)
            ).status_code == 409

            # Worker resumes from checkpoint -> hits second approval gate2 (draft NOT re-executed!).
            assert await worker.run_once() is True
            assert len(provider.calls) == 1

            paused2 = (await c.get(f"/api/v1/workflow-executions/{exec_id}", headers=alice)).json()
            assert paused2["status"] == "awaiting_approval"
            assert paused2["current_node_key"] == "gate2"
            ap2_id = paused2["pending_approval_id"]
            assert ap2_id is not None and ap2_id != ap1_id

            # Approve gate2 -> worker resumes -> executes publish -> finishes succeeded!
            await c.post(f"/api/v1/approvals/{ap2_id}/approve", headers=alice)
            assert await worker.run_once() is True

            final = (await c.get(f"/api/v1/workflow-executions/{exec_id}", headers=alice)).json()
            assert final["status"] == "succeeded"
            assert len(provider.calls) == 2
            assert "STEP1:Draft: Launch notes" in provider.calls[1]
            assert [s["node_key"] for s in final["steps"]] == [
                "draft",
                "gate1",
                "gate2",
                "publish",
            ]

            # Rejection path on a second run terminates cleanly without executing publish.
            enq2 = await c.post(
                f"/api/v1/workflows/{wf_id}/run",
                headers=alice,
                json={"message": "Bad draft"},
            )
            exec2_id = enq2.json()["id"]
            assert await worker.run_once() is True
            p_rej = (await c.get(f"/api/v1/workflow-executions/{exec2_id}", headers=alice)).json()
            rej_ap_id = p_rej["pending_approval_id"]
            rej = await c.post(
                f"/api/v1/approvals/{rej_ap_id}/reject",
                headers=alice,
                json={"comment": "Needs revisions"},
            )
            assert rej.status_code == 200
            assert rej.json()["status"] == "rejected"
            after_rej = (
                await c.get(f"/api/v1/workflow-executions/{exec2_id}", headers=alice)
            ).json()
            assert after_rej["status"] == "failed"
            assert after_rej["error_code"] == "approval_rejected"
            assert after_rej["error_message"] == "Needs revisions"
            # No publish call occurred for rejected run!
            assert len(provider.calls) == 3
        finally:
            await worker.close()


async def test_checkpoint_crash_recovery_skips_completed_nodes(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    calls_per_node: dict[str, int] = {}

    async def handler(prompt: str, _idx: int) -> str:
        if prompt.startswith("STEP1"):
            calls_per_node["s1"] = calls_per_node.get("s1", 0) + 1
            return "S1_DONE"
        calls_per_node["s2"] = calls_per_node.get("s2", 0) + 1
        if calls_per_node["s2"] == 1:
            return ProviderTimeoutError("Transient glitch on s2")
        return "S2_RECOVERED"

    settings = test_settings.model_copy(
        update={"worker_max_attempts": 2, "worker_retry_base_seconds": 0.01}
    )
    provider = ScriptedProvider(handler)
    app = await _make_app(settings, db_manager, provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        _, h = await _register_login(c, "recover@example.com")
        a1 = await _create_agent(c, h, "A1")
        a2 = await _create_agent(c, h, "A2")
        wf_id = (
            await c.post(
                "/api/v1/workflows",
                headers=h,
                json={
                    "name": "Recover WF",
                    "nodes": [
                        {"key": "start", "type": "start"},
                        {
                            "key": "s1",
                            "type": "agent",
                            "agent_id": a1,
                            "config": {"prompt_template": "STEP1:{{input.message}}"},
                        },
                        {
                            "key": "s2",
                            "type": "agent",
                            "agent_id": a2,
                            "config": {"prompt_template": "STEP2:{{steps.s1.output}}"},
                        },
                        {"key": "end", "type": "end"},
                    ],
                    "edges": [
                        {"source": "start", "target": "s1"},
                        {"source": "s1", "target": "s2"},
                        {"source": "s2", "target": "end"},
                    ],
                },
            )
        ).json()["id"]

        exec_id = (
            await c.post(f"/api/v1/workflows/{wf_id}/run", headers=h, json={"message": "X"})
        ).json()["id"]

        worker = WorkflowWorker(
            settings=settings,
            db_manager=db_manager,
            providers={"ollama": provider},
        )
        try:
            # First run: s1 succeeds (checkpointed!), s2 hits transient timeout -> requeued.
            assert await worker.run_once() is True
            mid = (await c.get(f"/api/v1/workflow-executions/{exec_id}", headers=h)).json()
            assert mid["status"] == "queued"

            await asyncio.sleep(0.05)

            # Second run: resumes from checkpoint -> s1 is NOT re-executed; s2 runs & succeeds!
            assert await worker.run_once() is True
            done = (await c.get(f"/api/v1/workflow-executions/{exec_id}", headers=h)).json()
            assert done["status"] == "succeeded"
            assert done["output_json"]["final_output"] == "S2_RECOVERED"
            assert calls_per_node["s1"] == 1
            assert calls_per_node["s2"] == 2
        finally:
            await worker.close()


async def test_cancellation_expired_approval_and_checkpoint_isolation(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    provider = ScriptedProvider(lambda _p, _i: asyncio.sleep(0, result="ok"))
    app = await _make_app(test_settings, db_manager, provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        _, h = await _register_login(c, "cancel@example.com")
        a1 = await _create_agent(c, h, "A1")
        wf_id = (
            await c.post(
                "/api/v1/workflows",
                headers=h,
                json={
                    "name": "Cancel WF",
                    "nodes": [
                        {"key": "start", "type": "start"},
                        {"key": "s1", "type": "agent", "agent_id": a1},
                        {
                            "key": "gate",
                            "type": "approval",
                            "config": {"display_name": "Gate", "timeout_seconds": 60},
                        },
                        {"key": "end", "type": "end"},
                    ],
                    "edges": [
                        {"source": "start", "target": "s1"},
                        {"source": "s1", "target": "gate"},
                        {"source": "gate", "target": "end"},
                    ],
                },
            )
        ).json()["id"]

        # 1. Cancel queued workflow immediately.
        q_id = (
            await c.post(f"/api/v1/workflows/{wf_id}/run", headers=h, json={"message": "Cancel me"})
        ).json()["id"]
        can1 = await c.post(f"/api/v1/workflow-executions/{q_id}/cancel", headers=h)
        assert can1.status_code == 200
        assert can1.json()["status"] == "cancelled"
        # Cancelling again is idempotent.
        can1_again = await c.post(f"/api/v1/workflow-executions/{q_id}/cancel", headers=h)
        assert can1_again.status_code == 200

        # 2. Cancel workflow paused at awaiting_approval -> cancels approval row too.
        p_id = (
            await c.post(f"/api/v1/workflows/{wf_id}/run", headers=h, json={"message": "Pause me"})
        ).json()["id"]
        worker = WorkflowWorker(
            settings=test_settings,
            db_manager=db_manager,
            providers={"ollama": provider},
        )
        try:
            assert await worker.run_once() is True
            paused = (await c.get(f"/api/v1/workflow-executions/{p_id}", headers=h)).json()
            assert paused["status"] == "awaiting_approval"
            ap_id = paused["pending_approval_id"]

            can2 = await c.post(f"/api/v1/workflow-executions/{p_id}/cancel", headers=h)
            assert can2.status_code == 200
            assert can2.json()["status"] == "cancelled"
            ap_after = await c.get(f"/api/v1/approvals/{ap_id}", headers=h)
            assert ap_after.json()["status"] == "cancelled"

            # 3. Expired approval cannot be approved (409).
            e_id = (
                await c.post(f"/api/v1/workflows/{wf_id}/run", headers=h, json={"message": "Exp"})
            ).json()["id"]
            assert await worker.run_once() is True
            exp_exec = (await c.get(f"/api/v1/workflow-executions/{e_id}", headers=h)).json()
            exp_ap_id = exp_exec["pending_approval_id"]

            async for session in db_manager.session():
                ap_row = await session.get(WorkflowExecutionApproval, UUID(exp_ap_id))
                assert ap_row is not None
                ap_row.expires_at = datetime.now(UTC) - timedelta(seconds=5)
                await session.commit()

            exp_try = await c.post(f"/api/v1/approvals/{exp_ap_id}/approve", headers=h)
            assert exp_try.status_code == 409
            assert exp_try.json()["error"]["code"] == "approval_expired"

            # 4. Checkpoint thread isolation & cleanup.
            saver = AsyncSQLAlchemyCheckpointSaver(db_manager.session_factory)
            cp_p = await saver.aget_tuple({"configurable": {"thread_id": p_id}})
            cp_q = await saver.aget_tuple({"configurable": {"thread_id": q_id}})
            assert cp_p is not None
            assert cp_q is None
            await saver.adelete_thread(p_id)
            assert await saver.aget_tuple({"configurable": {"thread_id": p_id}}) is None
            # Verify other execution's thread still exists untouched!
            assert await saver.aget_tuple({"configurable": {"thread_id": e_id}}) is not None

            # Verify execution status lookup on terminal cancelled execution rejects cancel (409).
            async for session in db_manager.session():
                ex_row = await session.get(WorkflowExecution, UUID(e_id))
                assert ex_row is not None and ex_row.status == "failed"
            assert (
                await c.post(f"/api/v1/workflow-executions/{e_id}/cancel", headers=h)
            ).status_code == 409
        finally:
            await worker.close()
