"""Tests for authenticated Agent CRUD, ownership isolation, and schema validation."""

from __future__ import annotations

from uuid import UUID, uuid4

from httpx2 import AsyncClient

from app.db.session import DatabaseManager
from app.models import Agent


async def _register_and_login(
    client: AsyncClient, email: str, password: str = "StrongPass123!"
) -> tuple[str, str]:
    reg = await client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert reg.status_code == 201
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    return reg.json()["id"], login.json()["access_token"]


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _agent_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": "Code Reviewer",
        "description": "Reviews code for correctness and security.",
        "system_prompt": "You are a careful senior software engineer.",
        "provider": "ollama",
        "model_name": "llama3.2",
        "temperature": 0.4,
        "max_tokens": 2048,
        "is_active": True,
    }
    payload.update(overrides)
    return payload


async def test_create_agent_persists_and_returns_safe_payload(
    async_client: AsyncClient,
    db_manager: DatabaseManager,
) -> None:
    user_id, token = await _register_and_login(async_client, "owner@example.com")

    response = await async_client.post(
        "/api/v1/agents",
        json=_agent_payload(),
        headers=_auth_header(token),
    )

    assert response.status_code == 201
    data = response.json()
    assert data["owner_id"] == user_id
    assert data["name"] == "Code Reviewer"
    assert data["provider"] == "ollama"
    assert data["model_name"] == "llama3.2"
    assert data["temperature"] == 0.4
    assert data["max_tokens"] == 2048
    assert data["is_active"] is True
    assert "hashed_password" not in data
    assert "password" not in data

    async for session in db_manager.session():
        stored = await session.get(Agent, UUID(data["id"]))
        assert stored is not None
        assert stored.name == "Code Reviewer"
        assert stored.owner_id == UUID(user_id)


async def test_unauthenticated_agent_requests_are_rejected(async_client: AsyncClient) -> None:
    random_id = str(uuid4())
    assert (await async_client.post("/api/v1/agents", json=_agent_payload())).status_code == 401
    assert (await async_client.get("/api/v1/agents")).status_code == 401
    assert (await async_client.get(f"/api/v1/agents/{random_id}")).status_code == 401
    assert (
        await async_client.patch(f"/api/v1/agents/{random_id}", json={"name": "Nope"})
    ).status_code == 401
    assert (await async_client.delete(f"/api/v1/agents/{random_id}")).status_code == 401


async def test_list_agents_is_strictly_scoped_and_paginated(async_client: AsyncClient) -> None:
    _, alice_token = await _register_and_login(async_client, "alice@example.com")
    _, bob_token = await _register_and_login(async_client, "bob@example.com")

    for index in range(3):
        res = await async_client.post(
            "/api/v1/agents",
            json=_agent_payload(name=f"Alice Agent {index}"),
            headers=_auth_header(alice_token),
        )
        assert res.status_code == 201

    bob_res = await async_client.post(
        "/api/v1/agents",
        json=_agent_payload(name="Bob Agent"),
        headers=_auth_header(bob_token),
    )
    assert bob_res.status_code == 201

    page_1 = await async_client.get(
        "/api/v1/agents?limit=2&offset=0",
        headers=_auth_header(alice_token),
    )
    assert page_1.status_code == 200
    body_1 = page_1.json()
    assert body_1["total"] == 3
    assert body_1["limit"] == 2
    assert body_1["offset"] == 0
    assert len(body_1["items"]) == 2
    assert all("Alice" in item["name"] for item in body_1["items"])

    page_2 = await async_client.get(
        "/api/v1/agents?limit=2&offset=2",
        headers=_auth_header(alice_token),
    )
    assert page_2.status_code == 200
    assert len(page_2.json()["items"]) == 1

    bob_list = await async_client.get("/api/v1/agents", headers=_auth_header(bob_token))
    assert bob_list.status_code == 200
    assert bob_list.json()["total"] == 1
    assert bob_list.json()["items"][0]["name"] == "Bob Agent"


async def test_cross_user_get_update_delete_return_404(async_client: AsyncClient) -> None:
    _, alice_token = await _register_and_login(async_client, "alice-iso@example.com")
    _, bob_token = await _register_and_login(async_client, "bob-iso@example.com")

    created = await async_client.post(
        "/api/v1/agents",
        json=_agent_payload(name="Alice Private Agent"),
        headers=_auth_header(alice_token),
    )
    assert created.status_code == 201
    agent_id = created.json()["id"]

    # Owner can retrieve
    owner_get = await async_client.get(
        f"/api/v1/agents/{agent_id}",
        headers=_auth_header(alice_token),
    )
    assert owner_get.status_code == 200

    # Other user receives consistent 404 on get/patch/delete
    for resp in (
        await async_client.get(f"/api/v1/agents/{agent_id}", headers=_auth_header(bob_token)),
        await async_client.patch(
            f"/api/v1/agents/{agent_id}",
            json={"name": "Hijacked"},
            headers=_auth_header(bob_token),
        ),
        await async_client.delete(f"/api/v1/agents/{agent_id}", headers=_auth_header(bob_token)),
    ):
        assert resp.status_code == 404
        assert resp.json() == {
            "error": {
                "code": "agent_not_found",
                "message": "Agent not found",
            }
        }

    # Verify agent remains unchanged and owned by Alice
    still_there = await async_client.get(
        f"/api/v1/agents/{agent_id}",
        headers=_auth_header(alice_token),
    )
    assert still_there.status_code == 200
    assert still_there.json()["name"] == "Alice Private Agent"


async def test_update_and_delete_owned_agent(async_client: AsyncClient) -> None:
    _, token = await _register_and_login(async_client, "editor@example.com")

    created = await async_client.post(
        "/api/v1/agents",
        json=_agent_payload(),
        headers=_auth_header(token),
    )
    agent_id = created.json()["id"]

    updated = await async_client.patch(
        f"/api/v1/agents/{agent_id}",
        json={"name": "Security Auditor", "temperature": 0.1, "description": None},
        headers=_auth_header(token),
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["name"] == "Security Auditor"
    assert body["temperature"] == 0.1
    assert body["description"] is None
    assert body["model_name"] == "llama3.2"

    # Reject explicit null on non-nullable fields
    bad_patch = await async_client.patch(
        f"/api/v1/agents/{agent_id}",
        json={"name": None},
        headers=_auth_header(token),
    )
    assert bad_patch.status_code == 422

    # Owner deletes agent
    deleted = await async_client.delete(
        f"/api/v1/agents/{agent_id}",
        headers=_auth_header(token),
    )
    assert deleted.status_code == 204

    after_delete = await async_client.get(
        f"/api/v1/agents/{agent_id}",
        headers=_auth_header(token),
    )
    assert after_delete.status_code == 404


async def test_agent_validation_rules(async_client: AsyncClient) -> None:
    _, token = await _register_and_login(async_client, "validator@example.com")
    headers = _auth_header(token)

    invalid_cases = [
        _agent_payload(name="   "),
        _agent_payload(system_prompt="   "),
        _agent_payload(model_name="   "),
        _agent_payload(provider="unsupported-llm"),
        _agent_payload(temperature=-0.1),
        _agent_payload(temperature=2.1),
        _agent_payload(max_tokens=0),
        _agent_payload(max_tokens=100000),
        _agent_payload(api_key="should-not-be-allowed"),
    ]

    for payload in invalid_cases:
        resp = await async_client.post("/api/v1/agents", json=payload, headers=headers)
        assert resp.status_code == 422, f"Expected 422 for {payload}"
