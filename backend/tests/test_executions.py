"""Tests for agent execution lifecycle, provider endpoints, and execution history ownership."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from httpx2 import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from app.models import AgentExecution
from app.providers.base import (
    ChatGenerationRequest,
    ChatGenerationResult,
    InstalledModel,
    ProviderStatus,
    ProviderTimeoutError,
    ProviderUnavailableError,
)


class FakeOllamaProvider:
    """Controlled test double implementing ModelProvider without network calls."""

    def __init__(
        self,
        *,
        connected: bool = True,
        version: str = "0.12.3",
        models: list[str] | None = None,
        response_text: str = "Real-style response from mock provider.",
        raise_on_list: Exception | None = None,
        raise_on_chat: Exception | None = None,
    ) -> None:
        self.connected = connected
        self.version = version
        self.models = models if models is not None else ["phi3:mini"]
        self.response_text = response_text
        self.raise_on_list = raise_on_list
        self.raise_on_chat = raise_on_chat
        self.last_chat_request: ChatGenerationRequest | None = None

    async def check_health(self) -> ProviderStatus:
        return ProviderStatus(
            provider="ollama",
            status="connected" if self.connected else "disconnected",
            version=self.version if self.connected else None,
        )

    async def list_models(self) -> list[InstalledModel]:
        if self.raise_on_list is not None:
            raise self.raise_on_list
        return [
            InstalledModel(
                name=name,
                tag=name.split(":", 1)[1] if ":" in name else None,
                size_bytes=123456,
                modified_at=datetime.now(UTC),
            )
            for name in self.models
        ]

    async def is_model_available(self, model_name: str) -> bool:
        models = await self.list_models()
        req = model_name.strip().lower()
        return any(
            m.name.lower() == req or (":" not in req and m.name.lower() == f"{req}:latest")
            for m in models
        )

    async def generate_chat(self, request: ChatGenerationRequest) -> ChatGenerationResult:
        self.last_chat_request = request
        if self.raise_on_chat is not None:
            raise self.raise_on_chat
        return ChatGenerationResult(
            response=self.response_text,
            model_name=request.model,
            prompt_tokens=21,
            completion_tokens=9,
            total_duration_ms=420,
        )

    async def close(self) -> None:
        return None


async def _make_client(
    test_settings: Settings,
    db_manager: DatabaseManager,
    fake_provider: FakeOllamaProvider,
) -> AsyncClient:
    app = create_app(settings=test_settings, providers={"ollama": fake_provider})
    await app.state.db.dispose()
    app.state.db = db_manager
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://testserver")


async def _register_and_login(
    client: AsyncClient, email: str, password: str = "StrongPass123!"
) -> tuple[str, str]:
    reg = await client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert reg.status_code == 201
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    return reg.json()["id"], login.json()["access_token"]


async def _create_agent(
    client: AsyncClient,
    token: str,
    **overrides: object,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": "Local Assistant",
        "system_prompt": "Answer concisely.",
        "provider": "ollama",
        "model_name": "phi3:mini",
        "temperature": 0.2,
        "max_tokens": 256,
        "is_active": True,
    }
    payload.update(overrides)
    resp = await client.post(
        "/api/v1/agents",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    return resp.json()


async def test_provider_status_and_models_endpoints(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    fake = FakeOllamaProvider(connected=True, version="0.14.0", models=["phi3:mini", "moondream"])
    async with await _make_client(test_settings, db_manager, fake) as client:
        assert (await client.get("/api/v1/providers/ollama/status")).status_code == 401
        assert (await client.get("/api/v1/providers/ollama/models")).status_code == 401

        _, token = await _register_and_login(client, "prov@example.com")
        headers = {"Authorization": f"Bearer {token}"}

        st = await client.get("/api/v1/providers/ollama/status", headers=headers)
        assert st.status_code == 200
        assert st.json() == {"provider": "ollama", "status": "connected", "version": "0.14.0"}

        models = await client.get("/api/v1/providers/ollama/models", headers=headers)
        assert models.status_code == 200
        assert [m["name"] for m in models.json()["models"]] == ["phi3:mini", "moondream"]


async def test_successful_execution_persists_record_and_metadata(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    fake = FakeOllamaProvider(response_text="42 is the answer.")
    async with await _make_client(test_settings, db_manager, fake) as client:
        user_id, token = await _register_and_login(client, "runner@example.com")
        agent = await _create_agent(client, token, temperature=0.35, max_tokens=512)
        agent_id = str(agent["id"])
        headers = {"Authorization": f"Bearer {token}"}

        res = await client.post(
            f"/api/v1/agents/{agent_id}/run",
            json={"message": "What is the answer?"},
            headers=headers,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "succeeded"
        assert body["response"] == "42 is the answer."
        assert body["model_name"] == "phi3:mini"
        assert body["provider"] == "ollama"
        assert body["prompt_tokens"] == 21
        assert body["completion_tokens"] == 9
        assert body["total_duration_ms"] == 420
        assert body["completed_at"] is not None

        assert fake.last_chat_request is not None
        assert fake.last_chat_request.temperature == 0.35
        assert fake.last_chat_request.max_tokens == 512
        assert fake.last_chat_request.system_prompt == "Answer concisely."

        # Verify persisted row
        async for session in db_manager.session():
            row = await session.get(AgentExecution, UUID(body["execution_id"]))
            assert row is not None
            assert row.owner_id == UUID(user_id)
            assert row.status == "succeeded"
            assert row.output_message == "42 is the answer."

        # History endpoint
        hist = await client.get(f"/api/v1/agents/{agent_id}/executions", headers=headers)
        assert hist.status_code == 200
        assert hist.json()["total"] == 1
        assert hist.json()["items"][0]["id"] == body["execution_id"]

        # Detail endpoint
        detail = await client.get(f"/api/v1/executions/{body['execution_id']}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["output_message"] == "42 is the answer."


async def test_failed_execution_persists_failed_status_and_never_leaves_running(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    fake = FakeOllamaProvider(raise_on_chat=ProviderTimeoutError("Ollama request timed out"))
    async with await _make_client(test_settings, db_manager, fake) as client:
        _, token = await _register_and_login(client, "timeout@example.com")
        agent = await _create_agent(client, token)
        headers = {"Authorization": f"Bearer {token}"}

        res = await client.post(
            f"/api/v1/agents/{agent['id']}/run",
            json={"message": "Trigger timeout"},
            headers=headers,
        )
        assert res.status_code == 504
        assert res.json()["error"]["code"] == "provider_timeout"

        hist = await client.get(f"/api/v1/agents/{agent['id']}/executions", headers=headers)
        assert hist.status_code == 200
        item = hist.json()["items"][0]
        assert item["status"] == "failed"
        assert item["error_code"] == "provider_timeout"
        assert item["completed_at"] is not None


async def test_execution_rejects_oversized_input_message(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    fake = FakeOllamaProvider()
    async with await _make_client(test_settings, db_manager, fake) as client:
        _, token = await _register_and_login(client, "oversize@example.com")
        agent = await _create_agent(client, token)
        headers = {"Authorization": f"Bearer {token}"}

        res = await client.post(
            f"/api/v1/agents/{agent['id']}/run",
            json={"message": "x" * 20000},
            headers=headers,
        )
        assert res.status_code == 422


async def test_inactive_agent_missing_model_and_unavailable_ollama_handling(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    # Inactive agent & model not installed
    fake = FakeOllamaProvider(models=["phi3:mini"])
    async with await _make_client(test_settings, db_manager, fake) as client:
        _, token = await _register_and_login(client, "guards@example.com")
        headers = {"Authorization": f"Bearer {token}"}

        inactive = await _create_agent(client, token, is_active=False)
        res_inactive = await client.post(
            f"/api/v1/agents/{inactive['id']}/run",
            json={"message": "Hello"},
            headers=headers,
        )
        assert res_inactive.status_code == 400
        assert res_inactive.json()["error"]["code"] == "agent_inactive"

        missing_model = await _create_agent(client, token, model_name="not-pulled:7b")
        res_missing = await client.post(
            f"/api/v1/agents/{missing_model['id']}/run",
            json={"message": "Hello"},
            headers=headers,
        )
        assert res_missing.status_code == 400
        assert res_missing.json()["error"]["code"] == "model_not_available"

    # Unavailable Ollama service
    down_fake = FakeOllamaProvider(
        connected=False,
        raise_on_list=ProviderUnavailableError("Ollama service is unreachable"),
    )
    async with await _make_client(test_settings, db_manager, down_fake) as client:
        _, token = await _register_and_login(client, "down@example.com")
        headers = {"Authorization": f"Bearer {token}"}
        agent = await _create_agent(client, token)

        st = await client.get("/api/v1/providers/ollama/status", headers=headers)
        assert st.status_code == 200
        assert st.json()["status"] == "disconnected"

        res_down = await client.post(
            f"/api/v1/agents/{agent['id']}/run",
            json={"message": "Hello"},
            headers=headers,
        )
        assert res_down.status_code == 503
        assert res_down.json()["error"]["code"] == "provider_unavailable"


async def test_execution_auth_and_cross_user_isolation(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    fake = FakeOllamaProvider()
    async with await _make_client(test_settings, db_manager, fake) as client:
        random_id = str(uuid4())
        assert (
            await client.post(f"/api/v1/agents/{random_id}/run", json={"message": "hi"})
        ).status_code == 401
        assert (await client.get(f"/api/v1/agents/{random_id}/executions")).status_code == 401
        assert (await client.get(f"/api/v1/executions/{random_id}")).status_code == 401

        _, alice_token = await _register_and_login(client, "alice-exec@example.com")
        _, bob_token = await _register_and_login(client, "bob-exec@example.com")

        agent = await _create_agent(client, alice_token)
        run = await client.post(
            f"/api/v1/agents/{agent['id']}/run",
            json={"message": "Private prompt"},
            headers={"Authorization": f"Bearer {alice_token}"},
        )
        assert run.status_code == 200
        exec_id = run.json()["execution_id"]

        bob_headers = {"Authorization": f"Bearer {bob_token}"}
        assert (
            await client.post(
                f"/api/v1/agents/{agent['id']}/run",
                json={"message": "Hijack"},
                headers=bob_headers,
            )
        ).status_code == 404
        assert (
            await client.get(f"/api/v1/agents/{agent['id']}/executions", headers=bob_headers)
        ).status_code == 404
        assert (
            await client.get(f"/api/v1/executions/{exec_id}", headers=bob_headers)
        ).status_code == 404
