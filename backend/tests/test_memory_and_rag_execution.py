"""Tests for persistent agent memory, RAG + memory execution injection, and workflow reuse."""

from __future__ import annotations

from uuid import UUID, uuid4

from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.embeddings.base import EmbeddingModelNotFoundError
from app.embeddings.schemas import (
    EmbeddingBatchResult,
    EmbeddingModelInfo,
    EmbeddingProviderStatus,
)
from app.knowledge.ranking import RetrievedChunk
from app.main import create_app
from app.models.agent_memory import AgentMemory
from app.providers.base import (
    ChatGenerationRequest,
    ChatGenerationResult,
    InstalledModel,
    ProviderStatus,
)
from app.tools.schemas import ToolCallRequest


class RecordingProvider:
    """Fake LLM provider recording every incoming ChatGenerationRequest."""

    def __init__(self, responses: list[ChatGenerationResult] | None = None) -> None:
        self.requests: list[ChatGenerationRequest] = []
        self._responses = list(responses or [])

    async def check_health(self) -> ProviderStatus:
        return ProviderStatus(provider="ollama", status="connected", version="0.40.25")

    async def list_models(self) -> list[InstalledModel]:
        return [InstalledModel(name="phi3:mini")]

    async def is_model_available(self, model_name: str) -> bool:
        return model_name == "phi3:mini"

    async def generate_chat(self, request: ChatGenerationRequest) -> ChatGenerationResult:
        self.requests.append(request)
        if self._responses:
            return self._responses.pop(0)
        return ChatGenerationResult(
            response="Grounded answer from model.",
            model_name=request.model,
            prompt_tokens=20,
            completion_tokens=10,
            total_duration_ms=42,
        )

    async def close(self) -> None:
        return None


class StubEmbeddingProvider:
    def __init__(self, *, model_available: bool = True, dimensions: int = 4) -> None:
        self.model = "nomic-embed-text"
        self.dimensions = dimensions
        self.model_available = model_available

    def get_model_info(self) -> EmbeddingModelInfo:
        return EmbeddingModelInfo(provider="ollama", model=self.model, dimensions=self.dimensions)

    async def check_health(self) -> EmbeddingProviderStatus:
        return EmbeddingProviderStatus(
            provider="ollama",
            status="connected",
            model=self.model,
            dimensions=self.dimensions,
            model_available=self.model_available,
            version="0.40.25",
        )

    async def list_models(self) -> list[str]:
        return [self.model] if self.model_available else []

    async def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult:
        if not self.model_available:
            raise EmbeddingModelNotFoundError("Embedding model not installed.")
        return EmbeddingBatchResult(
            model=self.model,
            dimensions=self.dimensions,
            embeddings=tuple((0.1, 0.2, 0.3, 0.4) for _ in texts),
            total_duration_ms=2,
        )

    async def embed_query(self, query: str) -> EmbeddingBatchResult:
        return await self.embed_texts([query])

    async def close(self) -> None:
        return None


class StubVectorRepository:
    def __init__(self, hits: list[RetrievedChunk]) -> None:
        self._hits = hits
        self.queries: list[dict[str, object]] = []

    async def search_chunks(
        self,
        *,
        owner_id: UUID,
        knowledge_base_ids: list[UUID],
        query_vector: list[float],
        embedding_model: str,
        embedding_dimensions: int,
        top_k: int,
        similarity_threshold: float,
    ) -> list[RetrievedChunk]:
        self.queries.append(
            {
                "owner_id": owner_id,
                "knowledge_base_ids": list(knowledge_base_ids),
                "top_k": top_k,
                "similarity_threshold": similarity_threshold,
            }
        )
        return [
            h
            for h in self._hits
            if h.knowledge_base_id in knowledge_base_ids
            and h.similarity_score >= similarity_threshold
        ][:top_k]


async def _auth_headers(client: AsyncClient, email: str) -> dict[str, str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def _create_agent(client: AsyncClient, headers: dict[str, str], name: str) -> str:
    res = await client.post(
        "/api/v1/agents",
        headers=headers,
        json={
            "name": name,
            "system_prompt": f"You are {name}.",
            "provider": "ollama",
            "model_name": "phi3:mini",
        },
    )
    assert res.status_code == 201
    return res.json()["id"]


async def test_memory_crud_filters_and_isolation(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    llm = RecordingProvider()
    # Missing embedding model should still let memory CRUD work cleanly (embedding_model=None)
    embedder = StubEmbeddingProvider(model_available=False)
    app = create_app(
        settings=test_settings,
        providers={"ollama": llm},
        embedding_provider=embedder,
    )
    await app.state.db.dispose()
    app.state.db = db_manager

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        alice = await _auth_headers(client, "mem-alice@example.com")
        bob = await _auth_headers(client, "mem-bob@example.com")
        agent_a = await _create_agent(client, alice, "Agent A")
        agent_b = await _create_agent(client, alice, "Agent B")

        # Create memories on Agent A
        m1 = await client.post(
            f"/api/v1/agents/{agent_a}/memories",
            headers=alice,
            json={
                "memory_type": "preference",
                "content": "Always respond in concise bullet points.",
            },
        )
        assert m1.status_code == 201
        m1_body = m1.json()
        assert m1_body["embedding_model"] is None
        assert m1_body["is_active"] is True

        m2 = await client.post(
            f"/api/v1/agents/{agent_a}/memories",
            headers=alice,
            json={
                "memory_type": "fact",
                "content": "Primary repo is AgentFlow.",
                "is_active": False,
            },
        )
        assert m2.status_code == 201

        # Filter by memory_type and is_active
        prefs = await client.get(
            f"/api/v1/agents/{agent_a}/memories?memory_type=preference",
            headers=alice,
        )
        assert prefs.status_code == 200
        assert prefs.json()["total"] == 1

        inactive = await client.get(
            f"/api/v1/agents/{agent_a}/memories?is_active=false",
            headers=alice,
        )
        assert inactive.status_code == 200
        assert inactive.json()["total"] == 1

        # Agent B cannot see Agent A's memories
        agent_b_list = await client.get(f"/api/v1/agents/{agent_b}/memories", headers=alice)
        assert agent_b_list.status_code == 200
        assert agent_b_list.json()["total"] == 0

        # Bob cannot access Alice's memory (uniform 404)
        mem_id = m1_body["id"]
        assert (
            await client.get(f"/api/v1/agents/{agent_a}/memories/{mem_id}", headers=bob)
        ).status_code == 404
        assert (
            await client.patch(
                f"/api/v1/agents/{agent_a}/memories/{mem_id}",
                headers=bob,
                json={"content": "tampered"},
            )
        ).status_code == 404
        assert (
            await client.delete(f"/api/v1/agents/{agent_a}/memories/{mem_id}", headers=bob)
        ).status_code == 404

        # Update and delete
        updated = await client.patch(
            f"/api/v1/agents/{agent_a}/memories/{mem_id}",
            headers=alice,
            json={"content": "Prefer concise TypeScript examples.", "is_active": False},
        )
        assert updated.status_code == 200
        assert updated.json()["is_active"] is False

        deleted = await client.delete(f"/api/v1/agents/{agent_a}/memories/{mem_id}", headers=alice)
        assert deleted.status_code == 204


async def test_execution_injects_rag_and_memory_and_never_auto_saves_conversations(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    settings = test_settings.model_copy(update={"embedding_dimensions": 4})
    llm = RecordingProvider(
        responses=[
            ChatGenerationResult(
                response="",
                model_name="phi3:mini",
                tool_calls=(ToolCallRequest(name="calculator", arguments={"expression": "2 + 3"}),),
            ),
            ChatGenerationResult(
                response="According to architecture.md, the answer is 5.",
                model_name="phi3:mini",
                prompt_tokens=30,
                completion_tokens=12,
                total_duration_ms=55,
            ),
        ]
    )
    embedder = StubEmbeddingProvider(model_available=True, dimensions=4)
    # Repository initialized with placeholder KB ID; updated after creating KB
    repo = StubVectorRepository([])
    app = create_app(
        settings=settings,
        providers={"ollama": llm},
        embedding_provider=embedder,
        vector_repository=repo,
    )
    await app.state.db.dispose()
    app.state.db = db_manager

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        alice = await _auth_headers(client, "rag-run@example.com")
        agent_id = await _create_agent(client, alice, "RAG Agent")
        kb_id = (
            await client.post("/api/v1/knowledge-bases", headers=alice, json={"name": "Specs"})
        ).json()["id"]

        # Enable calculator tool and bind KB
        await client.put(
            f"/api/v1/agents/{agent_id}/tools",
            headers=alice,
            json={"bindings": [{"tool_name": "calculator", "enabled": True}]},
        )
        await client.put(
            f"/api/v1/agents/{agent_id}/knowledge",
            headers=alice,
            json={"bindings": [{"knowledge_base_id": kb_id, "enabled": True}]},
        )

        # Add one active memory and one inactive memory
        await client.post(
            f"/api/v1/agents/{agent_id}/memories",
            headers=alice,
            json={"memory_type": "preference", "content": "Cite exact page numbers."},
        )
        await client.post(
            f"/api/v1/agents/{agent_id}/memories",
            headers=alice,
            json={
                "memory_type": "fact",
                "content": "INACTIVE_SECRET_MEMORY",
                "is_active": False,
            },
        )

        # Populate vector hit for the bound KB
        chunk_id = uuid4()
        doc_id = uuid4()
        repo._hits = [  # noqa: SLF001
            RetrievedChunk(
                chunk_id=chunk_id,
                document_id=doc_id,
                knowledge_base_id=UUID(kb_id),
                source_filename="architecture.md",
                page_number=4,
                chunk_index=1,
                text="AgentFlow enforces strict ownership on all knowledge bases.",
                similarity_score=0.92,
            )
        ]

        run_res = await client.post(
            f"/api/v1/agents/{agent_id}/run",
            headers=alice,
            json={"message": "How is ownership enforced and what is 2+3?"},
        )
        assert run_res.status_code == 200
        body = run_res.json()
        assert body["status"] == "succeeded"
        assert body["tool_call_count"] == 1
        assert body["retrieval"] is not None
        assert body["retrieval"]["memory_count"] == 1
        assert body["retrieval"]["knowledge_bases_searched"] == [kb_id]
        assert body["retrieval"]["retrieved_chunk_ids"] == [str(chunk_id)]
        assert body["retrieval"]["sources"][0]["source_filename"] == "architecture.md"
        assert body["retrieval"]["sources"][0]["page_number"] == 4
        assert "embedding" not in body["retrieval"]["sources"][0]

        # Verify distinct system messages kept prompt, memory, knowledge, and user input separate
        first_req = llm.requests[0]
        sent_msgs = first_req.resolved_messages()
        assert len(sent_msgs) == 4
        assert sent_msgs[0].role == "system"
        assert sent_msgs[0].content == "You are RAG Agent."
        assert sent_msgs[1].role == "system"
        assert "Cite exact page numbers." in sent_msgs[1].content
        assert "INACTIVE_SECRET_MEMORY" not in sent_msgs[1].content
        assert sent_msgs[2].role == "system"
        assert "UNTRUSTED REFERENCE DATA" in sent_msgs[2].content
        assert "architecture.md" in sent_msgs[2].content
        assert "page 4" in sent_msgs[2].content
        assert "<SOURCE" in sent_msgs[2].content
        assert "</SOURCE>" in sent_msgs[2].content
        assert sent_msgs[3].role == "user"
        assert sent_msgs[3].content == "How is ownership enforced and what is 2+3?"

        # Verify execution GET returns persisted retrieval citations
        exec_get = await client.get(f"/api/v1/executions/{body['execution_id']}", headers=alice)
        assert exec_get.status_code == 200
        assert exec_get.json()["retrieval"]["sources"][0]["chunk_id"] == str(chunk_id)

        # Verify conversation was NOT automatically saved to agent memories
        async for session in db_manager.session():
            all_mems = (
                (
                    await session.execute(
                        select(AgentMemory).where(AgentMemory.agent_id == UUID(agent_id))
                    )
                )
                .scalars()
                .all()
            )
            assert len(all_mems) == 2


async def test_unbound_agent_preserves_sprint3_behavior(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    llm = RecordingProvider()
    embedder = StubEmbeddingProvider(model_available=False)
    app = create_app(
        settings=test_settings,
        providers={"ollama": llm},
        embedding_provider=embedder,
    )
    await app.state.db.dispose()
    app.state.db = db_manager

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        headers = await _auth_headers(client, "unbound@example.com")
        agent_id = await _create_agent(client, headers, "Plain Agent")
        res = await client.post(
            f"/api/v1/agents/{agent_id}/run",
            headers=headers,
            json={"message": "Hello"},
        )
        assert res.status_code == 200
        assert res.json()["retrieval"] is None
        sent_msgs = llm.requests[0].resolved_messages()
        assert len(sent_msgs) == 2
        assert sent_msgs[0].role == "system"
        assert sent_msgs[1].role == "user"


async def test_workflow_node_uses_agent_rag_bindings_and_memory(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    settings = test_settings.model_copy(update={"embedding_dimensions": 4})
    llm = RecordingProvider()
    embedder = StubEmbeddingProvider(model_available=True, dimensions=4)
    repo = StubVectorRepository([])
    app = create_app(
        settings=settings,
        providers={"ollama": llm},
        embedding_provider=embedder,
        vector_repository=repo,
    )
    await app.state.db.dispose()
    app.state.db = db_manager

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        headers = await _auth_headers(client, "wf-rag@example.com")
        a1 = await _create_agent(client, headers, "Researcher")
        a2 = await _create_agent(client, headers, "Writer")
        kb_id = (
            await client.post("/api/v1/knowledge-bases", headers=headers, json={"name": "WF KB"})
        ).json()["id"]

        # Only bind KB & memory to Researcher, NOT Writer
        await client.put(
            f"/api/v1/agents/{a1}/knowledge",
            headers=headers,
            json={"bindings": [{"knowledge_base_id": kb_id, "enabled": True}]},
        )
        await client.post(
            f"/api/v1/agents/{a1}/memories",
            headers=headers,
            json={"memory_type": "project_context", "content": "Researcher context note."},
        )
        repo._hits = [  # noqa: SLF001
            RetrievedChunk(
                chunk_id=uuid4(),
                document_id=uuid4(),
                knowledge_base_id=UUID(kb_id),
                source_filename="wf-guide.txt",
                page_number=None,
                chunk_index=0,
                text="Workflow KB fact.",
                similarity_score=0.85,
            )
        ]

        wf = await client.post(
            "/api/v1/workflows",
            headers=headers,
            json={
                "name": "RAG Workflow",
                "nodes": [
                    {"key": "start", "type": "start"},
                    {
                        "key": "research",
                        "type": "agent",
                        "agent_id": a1,
                        "config": {"prompt_template": "Research: {{input.message}}"},
                    },
                    {
                        "key": "write",
                        "type": "agent",
                        "agent_id": a2,
                        "config": {"prompt_template": "Summarize: {{steps.research.output}}"},
                    },
                    {"key": "end", "type": "end"},
                ],
                "edges": [
                    {"source": "start", "target": "research"},
                    {"source": "research", "target": "write"},
                    {"source": "write", "target": "end"},
                ],
            },
        )
        assert wf.status_code == 201
        wf_id = wf.json()["id"]

        run = await client.post(
            f"/api/v1/workflows/{wf_id}/run",
            headers=headers,
            json={"message": "Explain RAG"},
        )
        assert run.status_code == 202
        exec_id = run.json()["id"]

        from app.worker import WorkflowWorker

        worker = WorkflowWorker(
            settings=settings,
            db_manager=db_manager,
            providers={"ollama": llm},
            embedding_provider=embedder,
            vector_repository=repo,
        )
        try:
            assert await worker.run_once() is True
        finally:
            await worker.close()

        done = await client.get(f"/api/v1/workflow-executions/{exec_id}", headers=headers)
        assert done.status_code == 200
        assert done.json()["status"] == "succeeded"

        # Researcher received memory + untrusted knowledge; Writer did not.
        r_msgs = llm.requests[0].resolved_messages()
        w_msgs = llm.requests[1].resolved_messages()
        assert len(r_msgs) == 4
        assert "Researcher context note." in r_msgs[1].content
        assert "Workflow KB fact." in r_msgs[2].content
        assert len(w_msgs) == 2
        assert "Researcher context note." not in w_msgs[0].content
