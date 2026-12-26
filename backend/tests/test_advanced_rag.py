"""Sprint 13 tests: CSV/JSON/HTML extraction, keyword/RRF retrieval, reranking, RAG eval."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.security import hash_password
from app.db.base import Base
from app.knowledge.extraction import DocumentExtractionError, extract_document
from app.knowledge.rag_eval import compute_rag_metrics
from app.knowledge.ranking import RetrievedChunk, reciprocal_rank_fusion
from app.knowledge.reranker import LexicalOverlapReranker, safe_rerank
from app.knowledge.retrieval import KnowledgeRetrievalService, PgVectorRetrievalRepository
from app.models.document_chunk import DocumentChunk
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_document import KnowledgeDocument
from app.models.user import User


def test_extract_csv_json_and_html_safely() -> None:
    # HTML strips script/style contents completely (XSS / prompt-noise hardening).
    html_bytes = (
        b"<html><head><style>.a{color:red}</style>"
        b"<script>alert('xss')</script></head>"
        b"<body><h1>AgentFlow Guide</h1><p>Hybrid retrieval works.</p></body></html>"
    )
    doc = extract_document(
        filename="guide.html",
        content=html_bytes,
        max_file_bytes=100_000,
        max_extracted_chars=50_000,
    )
    combined = doc.segments[0].text
    assert "AgentFlow Guide" in combined
    assert "Hybrid retrieval works." in combined
    assert "alert" not in combined
    assert "color:red" not in combined

    # JSON extraction.
    json_doc = extract_document(
        filename="config.json",
        content=b'{"service": "agentflow", "mode": "hybrid"}',
        max_file_bytes=100_000,
        max_extracted_chars=50_000,
    )
    assert '"service": "agentflow"' in json_doc.segments[0].text

    # Invalid JSON rejected cleanly.
    with pytest.raises(DocumentExtractionError, match="valid UTF-8 encoded JSON"):
        extract_document(
            filename="bad.json",
            content=b"{not json",
            max_file_bytes=100_000,
            max_extracted_chars=50_000,
        )

    # CSV extraction preserves column headers.
    csv_doc = extract_document(
        filename="models.csv",
        content=b"name,provider\nphi3:mini,ollama\n",
        max_file_bytes=100_000,
        max_extracted_chars=50_000,
    )
    assert "name: phi3:mini | provider: ollama" in csv_doc.segments[0].text
    assert csv_doc.metadata["row_count"] == 1


def test_rrf_reranker_fallback_and_rag_eval_metrics() -> None:
    c1 = RetrievedChunk(uuid4(), uuid4(), uuid4(), "a.md", 1, 0, "pgvector hybrid search", 0.65)
    c2 = RetrievedChunk(uuid4(), uuid4(), uuid4(), "b.md", 1, 1, "unrelated cooking recipe", 0.8)
    c3 = RetrievedChunk(
        uuid4(), uuid4(), uuid4(), "c.md", 2, 2, "hybrid search with pgvector rrf", 0.55
    )

    fused = reciprocal_rank_fusion([c1, c2], [c3, c1], top_k=3)
    assert fused[0].chunk_id == c1.chunk_id

    reranked = LexicalOverlapReranker().rerank(
        query="hybrid search pgvector rrf",
        chunks=[c1, c2, c3],
        top_k=2,
    )
    assert reranked[0].chunk_id == c3.chunk_id

    class _BrokenReranker:
        name = "broken"

        def rerank(self, *, query, chunks, top_k):
            raise RuntimeError("boom")

    fb, applied, note = safe_rerank(reranker=_BrokenReranker(), query="q", chunks=[c1, c2], top_k=2)
    assert applied is False
    assert note == "reranker_fallback"
    assert [c.chunk_id for c in fb] == [c1.chunk_id, c2.chunk_id]

    metrics = compute_rag_metrics(
        retrieved=[c1, c3],
        relevant_chunk_ids=[c3.chunk_id],
        expected_answer="pgvector hybrid rrf search",
        generated_answer="pgvector hybrid search uses rrf completely_invented_token",
    )
    assert metrics["precision_at_k"] == 0.5
    assert metrics["recall_at_k"] == 1.0
    assert metrics["mrr"] == 0.5
    assert metrics["context_term_coverage"] == 1.0
    assert metrics["answer_faithfulness_lexical"] < 1.0


async def test_keyword_and_hybrid_fallback_with_owner_isolation(tmp_path: Path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 's13_rag.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with factory() as session:
            u1 = User(email="rag1@example.com", hashed_password=hash_password("Passw0rd!123"))
            u2 = User(email="rag2@example.com", hashed_password=hash_password("Passw0rd!123"))
            session.add_all([u1, u2])
            await session.flush()

            kb1 = KnowledgeBase(owner_id=u1.id, name="Docs 1")
            kb2 = KnowledgeBase(owner_id=u2.id, name="Docs 2")
            session.add_all([kb1, kb2])
            await session.flush()

            d1 = KnowledgeDocument(
                knowledge_base_id=kb1.id,
                owner_id=u1.id,
                original_filename="architecture.md",
                display_filename="architecture.md",
                mime_type="text/markdown",
                file_size_bytes=120,
                checksum_sha256="a" * 64,
                status="completed",
                chunk_count=1,
            )
            d2 = KnowledgeDocument(
                knowledge_base_id=kb2.id,
                owner_id=u2.id,
                original_filename="secret.md",
                display_filename="secret.md",
                mime_type="text/markdown",
                file_size_bytes=120,
                checksum_sha256="b" * 64,
                status="completed",
                chunk_count=1,
            )
            session.add_all([d1, d2])
            await session.flush()

            session.add_all(
                [
                    DocumentChunk(
                        document_id=d1.id,
                        knowledge_base_id=kb1.id,
                        owner_id=u1.id,
                        chunk_index=0,
                        content="AgentFlow uses PostgreSQL pgvector and LangGraph orchestration.",
                        embedding=None,
                        embedding_model="nomic-embed-text",
                        embedding_dimensions=768,
                    ),
                    DocumentChunk(
                        document_id=d2.id,
                        knowledge_base_id=kb2.id,
                        owner_id=u2.id,
                        chunk_index=0,
                        content="Tenant two secret PostgreSQL LangGraph data.",
                        embedding=None,
                        embedding_model="nomic-embed-text",
                        embedding_dimensions=768,
                    ),
                ]
            )
            await session.commit()

            fake_embed = SimpleNamespace(
                get_model_info=lambda: SimpleNamespace(
                    provider="ollama", model="nomic-embed-text", dimensions=768
                ),
                embed_query=AsyncMock(
                    return_value=SimpleNamespace(
                        model="nomic-embed-text",
                        dimensions=768,
                        embeddings=([0.0] * 768,),
                    )
                ),
            )
            svc = KnowledgeRetrievalService(
                embedding_provider=fake_embed,  # type: ignore[arg-type]
                repository=PgVectorRetrievalRepository(session),
            )

            # Keyword mode strictly isolates tenant data and filters filename.
            kw = await svc.retrieve(
                owner_id=u1.id,
                knowledge_base_ids=[kb1.id, kb2.id],
                query="PostgreSQL LangGraph",
                mode="keyword",
                rerank=True,
                filename_contains="arch",
            )
            assert len(kw.results) == 1
            assert kw.results[0].source_filename == "architecture.md"
            assert kw.reranked is True

            # Hybrid mode gracefully falls back to keyword on SQLite with honest diagnostics.
            hyb = await svc.retrieve(
                owner_id=u1.id,
                knowledge_base_ids=[kb1.id],
                query="PostgreSQL LangGraph",
                mode="hybrid",
            )
            assert hyb.mode_requested == "hybrid"
            assert hyb.mode_used == "keyword"
            assert (
                hyb.diagnostics["semantic_fallback_reason"] == "vector_search_requires_postgresql"
            )
            assert len(hyb.results) == 1

            # Insufficient evidence flagged when nothing matches.
            empty = await svc.retrieve(
                owner_id=u1.id,
                knowledge_base_ids=[kb1.id],
                query="quantumbanana",
                mode="keyword",
            )
            assert empty.insufficient_evidence is True
    finally:
        await engine.dispose()
