"""Tests for LangGraph workflow execution, routing, failure handling, and API ownership."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID

from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from app.models import AgentExecution, WorkflowExecution, WorkflowStep
from app.providers.base import (
    ChatGenerationRequest,
    ChatGenerationResult,
    InstalledModel,
    ProviderStatus,
    ProviderTimeoutError,
)
from app.worker import WorkflowWorker


class ScriptedModelProvider:
    """Mock provider recording prompts and returning deterministic responses."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[ChatGenerationRequest] = []

    async def check_health(self) -> ProviderStatus:
        return ProviderStatus(provider="ollama", status="connected", version="0.40.25")

    async def list_models(self) -> list[InstalledModel]:
        return [InstalledModel(name="mock-wf:latest", modified_at=datetime.now(UTC))]

    async def is_model_available(self, model_name: str) -> bool:
        return True

    async def generate_chat(self, request: ChatGenerationRequest) -> ChatGenerationResult:
        self.calls.append(request)
        outcome = await self._handler(request, len(self.calls))
        if isinstance(outcome, BaseException):
            raise outcome
        return ChatGenerationResult(
            response=outcome,
            model_name=request.model,
            prompt_tokens=10,
            completion_tokens=5,
            total_duration_ms=25,
        )

    async def close(self) -> None:
        return None


async def _register_login(client: AsyncClient, email: str) -> tuple[str, dict[str, str]]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201
    tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPassword123!"},
        )
    ).json()["access_token"]
    return reg.json()["id"], {"Authorization": f"Bearer {tok}"}


async def _create_agent(
    client: AsyncClient,
    headers: dict[str, str],
    name: str,
    *,
    is_active: bool = True,
) -> str:
    resp = await client.post(
        "/api/v1/agents",
        headers=headers,
        json={
            "name": name,
            "system_prompt": f"You are {name}.",
            "provider": "ollama",
            "model_name": "mock-wf:latest",
            "temperature": 0.1,
            "max_tokens": 128,
            "is_active": is_active,
        },
    )
    assert resp.status_code == 201
    return resp.json()["id"]


async def _make_app(
    test_settings: Settings,
    db_manager: DatabaseManager,
    provider: ScriptedModelProvider,
):
    app = create_app(settings=test_settings, providers={"ollama": provider})
    await app.state.db.dispose()
    app.state.db = db_manager
    return app


async def _run_worker_once(
    settings: Settings,
    db_manager: DatabaseManager,
    provider: ScriptedModelProvider,
) -> bool:
    worker = WorkflowWorker(
        settings=settings,
        db_manager=db_manager,
        providers={"ollama": provider},
    )
    try:
        return await worker.run_once()
    finally:
        await worker.close()


async def test_sequential_multi_agent_langgraph_workflow(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    async def handler(req: ChatGenerationRequest, idx: int) -> str:
        prompt = req.resolved_messages()[-1].content
        if idx == 1:
            return f"RESEARCHED({prompt})"
        return f"ANALYZED({prompt})"

    provider = ScriptedModelProvider(handler)
    app = await _make_app(test_settings, db_manager, provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        _, h = await _register_login(c, "seq@example.com")
        research_id = await _create_agent(c, h, "Research Agent")
        analysis_id = await _create_agent(c, h, "Analysis Agent")

        wf = await c.post(
            "/api/v1/workflows",
            headers=h,
            json={
                "name": "Research and Analysis",
                "description": "Two-step DAG.",
                "nodes": [
                    {"key": "start", "type": "start"},
                    {
                        "key": "research",
                        "type": "agent",
                        "agent_id": research_id,
                        "config": {"prompt_template": "Research: {{input.message}}"},
                    },
                    {
                        "key": "analysis",
                        "type": "agent",
                        "agent_id": analysis_id,
                        "config": {"prompt_template": "Analyze: {{steps.research.output}}"},
                    },
                    {"key": "end", "type": "end"},
                ],
                "edges": [
                    {"source": "start", "target": "research"},
                    {"source": "research", "target": "analysis"},
                    {"source": "analysis", "target": "end"},
                ],
            },
        )
        assert wf.status_code == 201
        wf_id = wf.json()["id"]

        run = await c.post(
            f"/api/v1/workflows/{wf_id}/run",
            headers=h,
            json={"message": "Local LLMs"},
        )
        assert run.status_code == 202
        exec_id = run.json()["id"]
        assert run.json()["status"] == "queued"

        assert await _run_worker_once(test_settings, db_manager, provider) is True

        done = await c.get(f"/api/v1/workflow-executions/{exec_id}", headers=h)
        assert done.status_code == 200
        body = done.json()
        assert body["status"] == "succeeded"
        assert body["completed_nodes"] == 2
        assert body["total_nodes"] == 2
        assert body["output_json"]["final_output"] == (
            "ANALYZED(Analyze: RESEARCHED(Research: Local LLMs))"
        )
        assert [s["node_key"] for s in body["steps"]] == ["research", "analysis"]
        assert all(s["agent_execution_id"] is not None for s in body["steps"])

        # Each agent node created a real AgentExecution record.
        async for session in db_manager.session():
            agent_execs = (await session.execute(select(AgentExecution))).scalars().all()
            assert len(agent_execs) == 2

        # Steps endpoint returns ordered steps.
        steps = await c.get(f"/api/v1/workflow-executions/{body['id']}/steps", headers=h)
        assert steps.status_code == 200
        assert [s["sequence_number"] for s in steps.json()] == [1, 2]


async def test_conditional_routing_and_default_branch(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    async def handler(req: ChatGenerationRequest, _idx: int) -> str:
        prompt = req.resolved_messages()[-1].content
        if "Topic A" in prompt:
            return "SUFFICIENT: facts ready"
        if "Topic B" in prompt:
            return "MORE_ANALYSIS needed"
        return "DONE: " + prompt

    provider = ScriptedModelProvider(handler)
    app = await _make_app(test_settings, db_manager, provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        _, h = await _register_login(c, "cond@example.com")
        r_id = await _create_agent(c, h, "Research")
        w_id = await _create_agent(c, h, "Writer")
        a_id = await _create_agent(c, h, "Analyst")

        wf = await c.post(
            "/api/v1/workflows",
            headers=h,
            json={
                "name": "Conditional Pipeline",
                "nodes": [
                    {"key": "start", "type": "start"},
                    {"key": "research", "type": "agent", "agent_id": r_id},
                    {"key": "writer", "type": "agent", "agent_id": w_id},
                    {"key": "analysis", "type": "agent", "agent_id": a_id},
                    {"key": "end", "type": "end"},
                ],
                "edges": [
                    {"source": "start", "target": "research"},
                    {
                        "source": "research",
                        "target": "writer",
                        "priority": 0,
                        "condition": {
                            "field": "last_output",
                            "operator": "contains",
                            "value": "SUFFICIENT",
                        },
                    },
                    {
                        "source": "research",
                        "target": "analysis",
                        "is_default": True,
                        "priority": 1,
                    },
                    {"source": "writer", "target": "end"},
                    {"source": "analysis", "target": "end"},
                ],
            },
        )
        assert wf.status_code == 201
        wf_id = wf.json()["id"]

        # Branch A: matches SUFFICIENT -> writer
        enq_a = await c.post(
            f"/api/v1/workflows/{wf_id}/run",
            headers=h,
            json={"message": "Topic A"},
        )
        assert enq_a.status_code == 202
        assert await _run_worker_once(test_settings, db_manager, provider) is True
        run_a = await c.get(f"/api/v1/workflow-executions/{enq_a.json()['id']}", headers=h)
        assert [s["node_key"] for s in run_a.json()["steps"]] == ["research", "writer"]

        # Branch B: default fallback -> analysis
        enq_b = await c.post(
            f"/api/v1/workflows/{wf_id}/run",
            headers=h,
            json={"message": "Topic B"},
        )
        assert enq_b.status_code == 202
        assert await _run_worker_once(test_settings, db_manager, provider) is True
        run_b = await c.get(f"/api/v1/workflow-executions/{enq_b.json()['id']}", headers=h)
        assert [s["node_key"] for s in run_b.json()["steps"]] == ["research", "analysis"]


async def test_middle_node_failure_persists_completed_and_failed_steps(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    async def handler(_req: ChatGenerationRequest, idx: int):
        if idx == 1:
            return "First step succeeded"
        return ProviderTimeoutError("Second step timed out")

    provider = ScriptedModelProvider(handler)
    no_retry_settings = test_settings.model_copy(update={"worker_max_attempts": 1})
    app = await _make_app(no_retry_settings, db_manager, provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        _, h = await _register_login(c, "fail@example.com")
        a1 = await _create_agent(c, h, "Step 1")
        a2 = await _create_agent(c, h, "Step 2")

        wf = await c.post(
            "/api/v1/workflows",
            headers=h,
            json={
                "name": "Fail Mid",
                "nodes": [
                    {"key": "start", "type": "start"},
                    {"key": "s1", "type": "agent", "agent_id": a1},
                    {"key": "s2", "type": "agent", "agent_id": a2},
                    {"key": "end", "type": "end"},
                ],
                "edges": [
                    {"source": "start", "target": "s1"},
                    {"source": "s1", "target": "s2"},
                    {"source": "s2", "target": "end"},
                ],
            },
        )
        wf_id = wf.json()["id"]

        run = await c.post(f"/api/v1/workflows/{wf_id}/run", headers=h, json={"message": "Go"})
        assert run.status_code == 202
        assert await _run_worker_once(no_retry_settings, db_manager, provider) is True

        execs = await c.get(f"/api/v1/workflows/{wf_id}/executions", headers=h)
        assert execs.status_code == 200
        item = execs.json()["items"][0]
        assert item["status"] == "failed"
        assert item["error_code"] == "provider_timeout"
        assert item["completed_at"] is not None
        assert item["completed_nodes"] == 1
        assert [(s["node_key"], s["status"]) for s in item["steps"]] == [
            ("s1", "succeeded"),
            ("s2", "failed"),
        ]


async def test_workflow_timeout_and_state_limit_fail_cleanly(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    short_settings = test_settings.model_copy(
        update={
            "workflow_max_duration_seconds": 0.1,
            "workflow_max_state_bytes": 1024,
            "worker_max_attempts": 1,
        }
    )

    async def slow_handler(_req: ChatGenerationRequest, _idx: int) -> str:
        await asyncio.sleep(0.5)
        return "too late"

    provider = ScriptedModelProvider(slow_handler)
    app = await _make_app(short_settings, db_manager, provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        _, h = await _register_login(c, "wftimeout@example.com")
        a1 = await _create_agent(c, h, "Slow")
        wf_id = (
            await c.post(
                "/api/v1/workflows",
                headers=h,
                json={
                    "name": "Slow WF",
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

        res = await c.post(f"/api/v1/workflows/{wf_id}/run", headers=h, json={"message": "Go"})
        assert res.status_code == 202
        assert await _run_worker_once(short_settings, db_manager, provider) is True

        async for session in db_manager.session():
            row = (await session.execute(select(WorkflowExecution))).scalar_one()
            assert row.status == "failed"
            assert row.error_code == "workflow_timeout"

    # State byte limit exceeded
    state_limit_settings = test_settings.model_copy(
        update={
            "workflow_max_duration_seconds": 10.0,
            "workflow_max_state_bytes": 1024,
            "worker_max_attempts": 1,
        }
    )
    big_provider = ScriptedModelProvider(lambda _r, _i: asyncio.sleep(0, result="x" * 2048))
    app2 = await _make_app(state_limit_settings, db_manager, big_provider)
    async with AsyncClient(transport=ASGITransport(app=app2), base_url="http://testserver") as c:
        _, h = await _register_login(c, "wfstate@example.com")
        a1 = await _create_agent(c, h, "Big")
        wf_id = (
            await c.post(
                "/api/v1/workflows",
                headers=h,
                json={
                    "name": "Big WF",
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
        res = await c.post(f"/api/v1/workflows/{wf_id}/run", headers=h, json={"message": "Go"})
        assert res.status_code == 202
        exec_id = res.json()["id"]
        assert await _run_worker_once(state_limit_settings, db_manager, big_provider) is True
        done = await c.get(f"/api/v1/workflow-executions/{exec_id}", headers=h)
        assert done.json()["status"] == "failed"
        assert done.json()["error_code"] == "workflow_state_limit_exceeded"


async def test_workflow_ownership_cross_user_isolation_and_crud(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    provider = ScriptedModelProvider(lambda _r, _i: asyncio.sleep(0, result="ok"))
    app = await _make_app(test_settings, db_manager, provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        assert (await c.get("/api/v1/workflows")).status_code == 401

        _, alice_h = await _register_login(c, "alice-wf@example.com")
        _, bob_h = await _register_login(c, "bob-wf@example.com")
        alice_agent = await _create_agent(c, alice_h, "Alice Agent")
        inactive_agent = await _create_agent(c, alice_h, "Inactive Agent", is_active=False)

        # Bob cannot reference Alice's agent
        cross_agent = await c.post(
            "/api/v1/workflows",
            headers=bob_h,
            json={
                "name": "Steal Agent",
                "nodes": [
                    {"key": "start", "type": "start"},
                    {"key": "s1", "type": "agent", "agent_id": alice_agent},
                    {"key": "end", "type": "end"},
                ],
                "edges": [
                    {"source": "start", "target": "s1"},
                    {"source": "s1", "target": "end"},
                ],
            },
        )
        assert cross_agent.status_code == 400
        assert cross_agent.json()["error"]["code"] == "invalid_workflow_agent"

        # Inactive agent rejected
        inactive_wf = await c.post(
            "/api/v1/workflows",
            headers=alice_h,
            json={
                "name": "Inactive Ref",
                "nodes": [
                    {"key": "start", "type": "start"},
                    {"key": "s1", "type": "agent", "agent_id": inactive_agent},
                    {"key": "end", "type": "end"},
                ],
                "edges": [
                    {"source": "start", "target": "s1"},
                    {"source": "s1", "target": "end"},
                ],
            },
        )
        assert inactive_wf.status_code == 400
        assert inactive_wf.json()["error"]["code"] == "workflow_agent_inactive"

        # Valid workflow owned by Alice
        wf_id = (
            await c.post(
                "/api/v1/workflows",
                headers=alice_h,
                json={
                    "name": "Alice WF",
                    "nodes": [
                        {"key": "start", "type": "start"},
                        {"key": "s1", "type": "agent", "agent_id": alice_agent},
                        {"key": "end", "type": "end"},
                    ],
                    "edges": [
                        {"source": "start", "target": "s1"},
                        {"source": "s1", "target": "end"},
                    ],
                },
            )
        ).json()["id"]

        enq = await c.post(
            f"/api/v1/workflows/{wf_id}/run",
            headers=alice_h,
            json={"message": "Hello"},
        )
        assert enq.status_code == 202
        run_id = enq.json()["id"]
        assert await _run_worker_once(test_settings, db_manager, provider) is True

        # Bob gets 404 on every resource belonging to Alice
        assert (await c.get(f"/api/v1/workflows/{wf_id}", headers=bob_h)).status_code == 404
        assert (
            await c.patch(f"/api/v1/workflows/{wf_id}", headers=bob_h, json={"name": "Nope"})
        ).status_code == 404
        assert (await c.delete(f"/api/v1/workflows/{wf_id}", headers=bob_h)).status_code == 404
        assert (
            await c.post(f"/api/v1/workflows/{wf_id}/run", headers=bob_h, json={"message": "Nope"})
        ).status_code == 404
        assert (
            await c.get(f"/api/v1/workflows/{wf_id}/executions", headers=bob_h)
        ).status_code == 404
        assert (
            await c.get(f"/api/v1/workflow-executions/{run_id}", headers=bob_h)
        ).status_code == 404
        assert (
            await c.get(f"/api/v1/workflow-executions/{run_id}/steps", headers=bob_h)
        ).status_code == 404

        # Alice updates and deletes cleanly
        patched = await c.patch(
            f"/api/v1/workflows/{wf_id}",
            headers=alice_h,
            json={"name": "Alice WF Renamed"},
        )
        assert patched.status_code == 200
        assert patched.json()["name"] == "Alice WF Renamed"

        listing = await c.get("/api/v1/workflows", headers=alice_h)
        assert listing.status_code == 200
        assert listing.json()["total"] == 1
        assert listing.json()["items"][0]["last_execution_status"] == "succeeded"

        deleted = await c.delete(f"/api/v1/workflows/{wf_id}", headers=alice_h)
        assert deleted.status_code == 204
        assert (await c.get(f"/api/v1/workflows/{wf_id}", headers=alice_h)).status_code == 404

        # Steps cascaded on delete
        async for session in db_manager.session():
            steps_left = (
                (
                    await session.execute(
                        select(WorkflowStep).where(
                            WorkflowStep.workflow_execution_id == UUID(run_id)
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert steps_left == []
