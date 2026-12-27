"""Sprint 16 end-to-end V1.0 user journey test across all major platform modules."""

from __future__ import annotations

from pathlib import Path

from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.base import Base
from app.main import create_app


async def test_v1_end_to_end_platform_journey(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'v1_e2e.db'}"
    settings = Settings(
        database_url=db_url,
        jwt_secret_key="v1-e2e-test-secret-key-with-sufficient-entropy-012345",
        environment="test",
        allow_registration=True,
    )
    app = create_app(settings=settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        async with app.state.db.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        # 1. Health & V1.0 version check
        health = await client.get("/health")
        assert health.status_code == 200
        assert health.json()["version"] == "1.0.0"

        # 2. Register & login
        reg = await client.post(
            "/api/v1/auth/register",
            json={"email": "founder@example.com", "password": "StrongPassword!123"},
        )
        assert reg.status_code == 201
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "founder@example.com", "password": "StrongPassword!123"},
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # 3. Create organization & verify audit log
        org = await client.post(
            "/api/v1/organizations",
            json={"name": "AgentFlow V1", "slug": "agentflow-v1"},
            headers=headers,
        )
        assert org.status_code == 201, org.text
        org_id = org.json()["id"]
        assert org.json()["role"] == "owner"

        # 4. Create supervisor + worker agents
        sup = await client.post(
            "/api/v1/agents",
            json={
                "name": "Lead Coordinator",
                "system_prompt": "Coordinate tasks across specialized workers.",
                "provider": "ollama",
                "model_name": "phi3:mini",
            },
            headers=headers,
        )
        assert sup.status_code == 201, sup.text
        sup_id = sup.json()["id"]

        wrk = await client.post(
            "/api/v1/agents",
            json={
                "name": "Research Specialist",
                "system_prompt": "Research concisely.",
                "provider": "ollama",
                "model_name": "phi3:mini",
            },
            headers=headers,
        )
        assert wrk.status_code == 201, wrk.text
        wrk_id = wrk.json()["id"]

        # 5. Create multi-agent workflow with supervisor delegation + parallel branch
        wf = await client.post(
            "/api/v1/workflows",
            json={
                "name": "V1 Research Pipeline",
                "is_active": True,
                "nodes": [
                    {"key": "start", "type": "start"},
                    {
                        "key": "lead",
                        "type": "supervisor",
                        "agent_id": sup_id,
                        "config": {
                            "delegate_agent_ids": [wrk_id],
                            "max_delegations": 2,
                            "delegation_strategy": "round_robin",
                        },
                    },
                    {"key": "end", "type": "end"},
                ],
                "edges": [
                    {"source": "start", "target": "lead"},
                    {"source": "lead", "target": "end"},
                ],
            },
            headers=headers,
        )
        assert wf.status_code == 201, wf.text
        assert wf.json()["agent_node_count"] == 1

        # 6. Create knowledge base & verify keyword search endpoint returns honest empty state
        kb = await client.post(
            "/api/v1/knowledge-bases",
            json={"name": "V1 Engineering Docs"},
            headers=headers,
        )
        assert kb.status_code == 201, kb.text
        kb_id = kb.json()["id"]
        search = await client.post(
            f"/api/v1/knowledge-bases/{kb_id}/search",
            json={"query": "architecture", "mode": "keyword", "rerank": True},
            headers=headers,
        )
        assert search.status_code == 200, search.text
        assert search.json()["insufficient_evidence"] is True
        assert search.json()["mode_used"] == "keyword"

        # 7. Create evaluation dataset & suite
        ds = await client.post(
            "/api/v1/evaluations/datasets",
            json={"name": "V1 Smoke Set", "target_type": "agent"},
            headers=headers,
        )
        assert ds.status_code == 201, ds.text
        suite = await client.post(
            "/api/v1/evaluations/suites",
            json={
                "name": "V1 Deterministic Suite",
                "evaluators": [
                    {
                        "evaluator_type": "json_valid",
                        "name": "valid_json_output",
                        "config": {},
                        "weight": 1.0,
                        "required": True,
                    }
                ],
            },
            headers=headers,
        )
        assert suite.status_code == 201, suite.text

        # 8. Verify organization usage summary & audit logs reflect created resources
        usage = await client.get(f"/api/v1/organizations/{org_id}/usage", headers=headers)
        assert usage.status_code == 200
        assert usage.json()["agents_used"] == 2
        assert usage.json()["workflows_used"] == 1

        audit = await client.get(f"/api/v1/organizations/{org_id}/audit-logs", headers=headers)
        assert audit.status_code == 200
        assert audit.json()["total"] >= 1
