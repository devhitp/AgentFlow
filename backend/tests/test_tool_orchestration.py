"""Tests for bounded multi-round tool orchestration, safety limits, and persistence."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID

import pytest
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from app.models import AgentExecution, AgentExecutionToolCall
from app.providers.base import (
    ChatGenerationRequest,
    ChatGenerationResult,
    InstalledModel,
    ProviderStatus,
)
from app.tools.schemas import ToolCallRequest


class ScriptedToolProvider:
    """Provider test double returning a scripted sequence of ChatGenerationResult objects."""

    def __init__(self, script: list[ChatGenerationResult | BaseException]) -> None:
        self._script = list(script)
        self.requests: list[ChatGenerationRequest] = []

    async def check_health(self) -> ProviderStatus:
        return ProviderStatus(provider="ollama", status="connected", version="0.12.3")

    async def list_models(self) -> list[InstalledModel]:
        return [InstalledModel(name="mock-tool-model:latest", modified_at=datetime.now(UTC))]

    async def is_model_available(self, model_name: str) -> bool:
        return True

    async def generate_chat(self, request: ChatGenerationRequest) -> ChatGenerationResult:
        self.requests.append(request)
        if not self._script:
            raise AssertionError("ScriptedToolProvider received unexpected extra request")
        step = self._script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step

    async def close(self) -> None:
        return None


async def _setup_user_and_agent(
    client: AsyncClient,
    email: str,
    enabled_tools: list[str],
) -> tuple[dict[str, str], str]:
    await client.post("/api/v1/auth/register", json={"email": email, "password": "StrongPass123!"})
    token = (
        await client.post("/api/v1/auth/login", json={"email": email, "password": "StrongPass123!"})
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    agent = (
        await client.post(
            "/api/v1/agents",
            headers=headers,
            json={
                "name": "Tool Orchestrator",
                "system_prompt": "Use enabled tools carefully.",
                "provider": "ollama",
                "model_name": "mock-tool-model:latest",
                "temperature": 0.1,
                "max_tokens": 256,
            },
        )
    ).json()
    aid = agent["id"]
    if enabled_tools:
        res = await client.put(
            f"/api/v1/agents/{aid}/tools",
            headers=headers,
            json={"bindings": [{"tool_name": t, "enabled": True} for t in enabled_tools]},
        )
        assert res.status_code == 200
    return headers, aid


async def test_multi_round_tool_orchestration_and_persistence(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    provider = ScriptedToolProvider(
        [
            # Round 1: request two tools simultaneously
            ChatGenerationResult(
                response="",
                model_name="mock-tool-model:latest",
                prompt_tokens=40,
                completion_tokens=15,
                total_duration_ms=200,
                tool_calls=(
                    ToolCallRequest(name="calculator", arguments={"expression": "12 * 7"}),
                    ToolCallRequest(name="current_datetime", arguments={}),
                ),
            ),
            # Round 2: final response using tool outputs
            ChatGenerationResult(
                response="12 * 7 is 84, and the UTC time was checked.",
                model_name="mock-tool-model:latest",
                prompt_tokens=65,
                completion_tokens=12,
                total_duration_ms=150,
            ),
        ]
    )

    app = create_app(settings=test_settings, providers={"ollama": provider})
    await app.state.db.dispose()
    app.state.db = db_manager

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        headers, aid = await _setup_user_and_agent(
            c, "multi@example.com", ["calculator", "current_datetime"]
        )
        res = await c.post(
            f"/api/v1/agents/{aid}/run",
            headers=headers,
            json={"message": "What is 12*7 and what time is it in UTC?"},
        )

        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "succeeded"
        assert body["response"] == "12 * 7 is 84, and the UTC time was checked."
        assert body["tool_call_count"] == 2
        assert body["prompt_tokens"] == 105
        assert body["completion_tokens"] == 27
        assert body["total_duration_ms"] == 350

        calls = body["tool_calls"]
        assert len(calls) == 2
        assert calls[0]["tool_name"] == "calculator"
        assert calls[0]["round_number"] == 1
        assert calls[0]["sequence_number"] == 1
        assert calls[0]["status"] == "succeeded"
        assert calls[0]["output"]["result"] == 84
        assert calls[1]["tool_name"] == "current_datetime"
        assert calls[1]["sequence_number"] == 2
        assert calls[1]["output"]["timezone"] == "UTC"

        # Verify tool definitions were sent and tool outputs were passed back in round 2
        assert [t.name for t in provider.requests[0].tools] == ["calculator", "current_datetime"]
        round_2_roles = [m.role for m in provider.requests[1].resolved_messages()]
        assert round_2_roles == ["system", "user", "assistant", "tool", "tool"]

        # Verify persistence in DB and history API
        exec_id = body["execution_id"]
        hist = await c.get(f"/api/v1/agents/{aid}/executions", headers=headers)
        assert hist.status_code == 200
        assert hist.json()["items"][0]["tool_call_count"] == 2

        detail = await c.get(f"/api/v1/executions/{exec_id}", headers=headers)
        assert detail.status_code == 200
        assert len(detail.json()["tool_calls"]) == 2


async def test_disabled_tool_is_never_sent_and_never_executed(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    provider = ScriptedToolProvider(
        [
            ChatGenerationResult(
                response="",
                model_name="mock-tool-model:latest",
                tool_calls=(ToolCallRequest(name="calculator", arguments={"expression": "9 * 9"}),),
            ),
            ChatGenerationResult(
                response="I do not have permission to use the calculator tool.",
                model_name="mock-tool-model:latest",
            ),
        ]
    )

    app = create_app(settings=test_settings, providers={"ollama": provider})
    await app.state.db.dispose()
    app.state.db = db_manager

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        headers, aid = await _setup_user_and_agent(c, "perm@example.com", [])
        res = await c.post(
            f"/api/v1/agents/{aid}/run",
            headers=headers,
            json={"message": "Compute 9 * 9"},
        )
        assert res.status_code == 200
        # Disabled tools were NOT sent to the model.
        assert provider.requests[0].tools == ()
        # Even though the model requested calculator anyway, execution was blocked.
        call = res.json()["tool_calls"][0]
        assert call["status"] == "failed"
        assert call["error_code"] == "tool_not_authorized"
        assert call["output"] is None


async def test_max_round_limit_and_max_tool_call_limit_terminate_safely(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    limited_settings = test_settings.model_copy(
        update={"tool_max_rounds": 2, "tool_max_calls_per_execution": 3}
    )

    # Exceeds max rounds (keeps requesting calculator forever)
    round_provider = ScriptedToolProvider(
        [
            ChatGenerationResult(
                response="",
                model_name="mock-tool-model:latest",
                tool_calls=(ToolCallRequest(name="calculator", arguments={"expression": "1+1"}),),
            ),
            ChatGenerationResult(
                response="",
                model_name="mock-tool-model:latest",
                tool_calls=(ToolCallRequest(name="calculator", arguments={"expression": "2+2"}),),
            ),
        ]
    )

    app = create_app(settings=limited_settings, providers={"ollama": round_provider})
    await app.state.db.dispose()
    app.state.db = db_manager

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        headers, aid = await _setup_user_and_agent(c, "rounds@example.com", ["calculator"])
        res = await c.post(f"/api/v1/agents/{aid}/run", headers=headers, json={"message": "Loop"})
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "tool_round_limit_exceeded"

        hist = await c.get(f"/api/v1/agents/{aid}/executions", headers=headers)
        item = hist.json()["items"][0]
        assert item["status"] == "failed"
        assert item["error_code"] == "tool_round_limit_exceeded"
        assert item["completed_at"] is not None
        assert item["tool_call_count"] == 2

    # Exceeds max total tool calls in a single round
    calls_provider = ScriptedToolProvider(
        [
            ChatGenerationResult(
                response="",
                model_name="mock-tool-model:latest",
                tool_calls=tuple(
                    ToolCallRequest(name="calculator", arguments={"expression": f"{i}+1"})
                    for i in range(4)
                ),
            ),
        ]
    )

    app2 = create_app(settings=limited_settings, providers={"ollama": calls_provider})
    await app2.state.db.dispose()
    app2.state.db = db_manager

    async with AsyncClient(transport=ASGITransport(app=app2), base_url="http://testserver") as c:
        headers, aid = await _setup_user_and_agent(c, "calls@example.com", ["calculator"])
        res = await c.post(f"/api/v1/agents/{aid}/run", headers=headers, json={"message": "Spam"})
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "tool_call_limit_exceeded"


async def test_cancellation_marks_execution_failed_not_running(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    provider = ScriptedToolProvider([asyncio.CancelledError()])
    app = create_app(settings=test_settings, providers={"ollama": provider})
    await app.state.db.dispose()
    app.state.db = db_manager

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        headers, aid = await _setup_user_and_agent(c, "cancel@example.com", [])

    from app.services.agent import AgentService
    from app.services.execution import AgentExecutionService
    from app.services.tools import ToolBindingService

    async for session in db_manager.session():
        agent_service = AgentService(session)
        binding_service = ToolBindingService(
            session=session,
            agent_service=agent_service,
            registry=app.state.tool_registry,
        )
        exec_service = AgentExecutionService(
            session=session,
            agent_service=agent_service,
            providers={"ollama": provider},
            tool_binding_service=binding_service,
            tool_registry=app.state.tool_registry,
            tool_executor=app.state.tool_executor,
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
            me = await c.get("/api/v1/auth/me", headers=headers)
            owner_id = UUID(me.json()["id"])

        with pytest.raises(asyncio.CancelledError):
            await exec_service.run_agent(
                owner_id=owner_id,
                agent_id=UUID(aid),
                message="Cancel me",
            )

    async for session in db_manager.session():
        rows = (await session.execute(select(AgentExecution))).scalars().all()
        assert len(rows) == 1
        assert rows[0].status == "failed"
        assert rows[0].error_code == "execution_cancelled"
        assert rows[0].completed_at is not None

        tc_rows = (await session.execute(select(AgentExecutionToolCall))).scalars().all()
        assert tc_rows == []
