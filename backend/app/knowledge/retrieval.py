"""Reusable semantic, keyword, and RRF hybrid retrieval with optional local reranking."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from uuid import UUID

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.embeddings.base import EmbeddingError, EmbeddingProvider
from app.knowledge.ranking import RetrievedChunk, reciprocal_rank_fusion
from app.knowledge.reranker import LexicalOverlapReranker, Reranker, safe_rerank, tokenize_terms
from app.models.document_chunk import DocumentChunk
from app.models.knowledge_document import KnowledgeDocument

RetrievalMode = Literal["semantic", "keyword", "hybrid"]


@dataclass(frozen=True, slots=True)
class SearchResultBundle:
    """Retrieved chunks plus embedding metadata, mode diagnostics, and timing."""

    results: list[RetrievedChunk]
    embedding_model: str
    embedding_dimensions: int
    duration_ms: int
    mode_requested: str = "semantic"
    mode_used: str = "semantic"
    reranked: bool = False
    insufficient_evidence: bool = False
    diagnostics: dict[str, Any] = field(default_factory=dict)


class VectorRetrievalRepository(Protocol):
    """Repository interface isolating PostgreSQL pgvector queries for deterministic tests."""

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
    ) -> list[RetrievedChunk]: ...


def _apply_metadata_filter(
    hits: list[RetrievedChunk],
    *,
    document_ids: list[UUID] | None = None,
    filename_contains: str | None = None,
    page_number: int | None = None,
) -> list[RetrievedChunk]:
    if not hits:
        return []
    allowed_docs = set(document_ids) if document_ids else None
    needle = filename_contains.strip().lower() if filename_contains else None
    filtered: list[RetrievedChunk] = []
    for h in hits:
        if allowed_docs is not None and h.document_id not in allowed_docs:
            continue
        if needle and needle not in h.source_filename.lower():
            continue
        if page_number is not None and h.page_number != page_number:
            continue
        filtered.append(h)
    return filtered


class PgVectorRetrievalRepository:
    """Real PostgreSQL pgvector cosine-distance retrieval + dialect-safe keyword search.

    Never fabricates similarity search on SQLite: semantic search raises an explicit
    501 error if invoked against a non-PostgreSQL dialect.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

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
        bind = self._session.get_bind()
        if bind is None or bind.dialect.name != "postgresql":
            raise AppError(
                "Semantic vector search requires PostgreSQL with the pgvector extension.",
                code="vector_search_requires_postgresql",
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
            )

        if not knowledge_base_ids:
            return []

        distance_expr = DocumentChunk.embedding.cosine_distance(query_vector)
        similarity_expr = (1.0 - distance_expr).label("similarity_score")

        stmt = (
            select(
                DocumentChunk.id,
                DocumentChunk.document_id,
                DocumentChunk.knowledge_base_id,
                KnowledgeDocument.display_filename,
                DocumentChunk.metadata_json,
                DocumentChunk.chunk_index,
                DocumentChunk.content,
                similarity_expr,
            )
            .join(KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.owner_id == owner_id,
                DocumentChunk.knowledge_base_id.in_(knowledge_base_ids),
                DocumentChunk.embedding_model == embedding_model,
                DocumentChunk.embedding_dimensions == embedding_dimensions,
                KnowledgeDocument.status == "completed",
                KnowledgeDocument.owner_id == owner_id,
            )
            .order_by(distance_expr.asc())
            .limit(top_k)
        )

        rows = (await self._session.execute(stmt)).all()
        hits: list[RetrievedChunk] = []
        for (
            chunk_id,
            doc_id,
            kb_id,
            filename,
            meta,
            chunk_index,
            content,
            similarity,
        ) in rows:
            score = float(similarity) if similarity is not None else 0.0
            if score < similarity_threshold:
                continue
            page_num = meta.get("page_number") if isinstance(meta, dict) else None
            hits.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    document_id=doc_id,
                    knowledge_base_id=kb_id,
                    source_filename=filename,
                    page_number=page_num if isinstance(page_num, int) else None,
                    chunk_index=chunk_index,
                    text=content,
                    similarity_score=round(score, 4),
                )
            )
        return hits

    async def search_keyword_chunks(
        self,
        *,
        owner_id: UUID,
        knowledge_base_ids: list[UUID],
        query: str,
        top_k: int,
        document_ids: list[UUID] | None = None,
        filename_contains: str | None = None,
        page_number: int | None = None,
        max_candidates: int = 400,
    ) -> list[RetrievedChunk]:
        """Real parameterized lexical keyword search over owned completed chunks."""
        if not knowledge_base_ids:
            return []
        query_terms = set(tokenize_terms(query))
        if not query_terms:
            return []

        stmt = (
            select(
                DocumentChunk.id,
                DocumentChunk.document_id,
                DocumentChunk.knowledge_base_id,
                KnowledgeDocument.display_filename,
                DocumentChunk.metadata_json,
                DocumentChunk.chunk_index,
                DocumentChunk.content,
            )
            .join(KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.owner_id == owner_id,
                DocumentChunk.knowledge_base_id.in_(knowledge_base_ids),
                KnowledgeDocument.status == "completed",
                KnowledgeDocument.owner_id == owner_id,
            )
            .limit(max_candidates)
        )
        if document_ids:
            stmt = stmt.where(DocumentChunk.document_id.in_(document_ids))

        rows = (await self._session.execute(stmt)).all()
        query_norm = " ".join(query.lower().split())
        scored: list[tuple[float, RetrievedChunk]] = []
        for chunk_id, doc_id, kb_id, filename, meta, chunk_index, content in rows:
            page_num = meta.get("page_number") if isinstance(meta, dict) else None
            page_val = page_num if isinstance(page_num, int) else None
            if filename_contains and filename_contains.strip().lower() not in filename.lower():
                continue
            if page_number is not None and page_val != page_number:
                continue

            doc_lower = content.lower()
            doc_tokens = tokenize_terms(doc_lower)
            if not doc_tokens:
                continue
            doc_set = set(doc_tokens)
            matched_terms = query_terms & doc_set
            if not matched_terms:
                continue
            coverage = len(matched_terms) / len(query_terms)
            tf_hits = sum(1 for tok in doc_tokens if tok in matched_terms)
            tf_norm = min(1.0, tf_hits / max(len(query_terms) * 3, 1))
            phrase_bonus = 0.2 if (len(query_norm) >= 4 and query_norm in doc_lower) else 0.0
            score = round(min(1.0, 0.65 * coverage + 0.2 * tf_norm + phrase_bonus), 4)
            scored.append(
                (
                    score,
                    RetrievedChunk(
                        chunk_id=chunk_id,
                        document_id=doc_id,
                        knowledge_base_id=kb_id,
                        source_filename=filename,
                        page_number=page_val,
                        chunk_index=chunk_index,
                        text=content,
                        similarity_score=score,
                    ),
                )
            )
        scored.sort(key=lambda item: (-item[0], item[1].chunk_index))
        return [item[1] for item in scored[:top_k]]


class KnowledgeRetrievalService:
    """Coordinates semantic, keyword, and RRF hybrid retrieval with optional reranking."""

    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider,
        repository: VectorRetrievalRepository,
        reranker: Reranker | None = None,
    ) -> None:
        self._embedding_provider = embedding_provider
        self._repository = repository
        self._reranker = reranker or LexicalOverlapReranker()

    async def retrieve(
        self,
        *,
        owner_id: UUID,
        knowledge_base_ids: list[UUID],
        query: str,
        top_k: int = 5,
        similarity_threshold: float = 0.25,
        mode: RetrievalMode = "semantic",
        rerank: bool = False,
        document_ids: list[UUID] | None = None,
        filename_contains: str | None = None,
        page_number: int | None = None,
    ) -> SearchResultBundle:
        if not knowledge_base_ids:
            info = self._embedding_provider.get_model_info()
            return SearchResultBundle(
                results=[],
                embedding_model=info.model,
                embedding_dimensions=info.dimensions,
                duration_ms=0,
                mode_requested=mode,
                mode_used=mode,
                insufficient_evidence=True,
            )

        if top_k < 1 or top_k > 20:
            raise AppError("top_k must be between 1 and 20", code="invalid_top_k", status_code=422)
        if not (0.0 <= similarity_threshold <= 1.0):
            raise AppError(
                "similarity_threshold must be between 0.0 and 1.0",
                code="invalid_similarity_threshold",
                status_code=422,
            )

        started = time.perf_counter()
        info = self._embedding_provider.get_model_info()
        candidate_k = min(40, max(top_k * 3, top_k)) if rerank else top_k
        semantic_hits: list[RetrievedChunk] = []
        keyword_hits: list[RetrievedChunk] = []
        mode_used = mode
        diagnostics: dict[str, Any] = {}
        resolved_model = info.model
        resolved_dims = info.dimensions

        if mode in ("semantic", "hybrid"):
            try:
                embedded = await self._embedding_provider.embed_query(query)
                if embedded.dimensions != info.dimensions:
                    raise AppError(
                        "Embedding dimension mismatch detected during retrieval.",
                        code="embedding_dimension_mismatch",
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    )
                resolved_model = embedded.model
                resolved_dims = embedded.dimensions
                semantic_hits = await self._repository.search_chunks(
                    owner_id=owner_id,
                    knowledge_base_ids=knowledge_base_ids,
                    query_vector=list(embedded.embeddings[0]),
                    embedding_model=embedded.model,
                    embedding_dimensions=embedded.dimensions,
                    top_k=candidate_k,
                    similarity_threshold=similarity_threshold,
                )
                semantic_hits = _apply_metadata_filter(
                    semantic_hits,
                    document_ids=document_ids,
                    filename_contains=filename_contains,
                    page_number=page_number,
                )
            except EmbeddingError as exc:
                if mode == "semantic":
                    raise AppError(exc.message, code=exc.code, status_code=exc.status_code) from exc
                diagnostics["semantic_fallback_reason"] = exc.code
                mode_used = "keyword"
            except AppError as exc:
                if mode == "hybrid" and exc.code == "vector_search_requires_postgresql":
                    diagnostics["semantic_fallback_reason"] = exc.code
                    mode_used = "keyword"
                else:
                    raise

        if mode in ("keyword", "hybrid") and hasattr(self._repository, "search_keyword_chunks"):
            keyword_hits = await self._repository.search_keyword_chunks(
                owner_id=owner_id,
                knowledge_base_ids=knowledge_base_ids,
                query=query,
                top_k=candidate_k,
                document_ids=document_ids,
                filename_contains=filename_contains,
                page_number=page_number,
            )

        if mode == "keyword":
            merged = keyword_hits
        elif mode == "hybrid" and mode_used == "hybrid":
            merged = reciprocal_rank_fusion(semantic_hits, keyword_hits, top_k=candidate_k)
        elif mode == "hybrid":
            merged = keyword_hits
        else:
            merged = semantic_hits

        diagnostics["semantic_candidates"] = len(semantic_hits)
        diagnostics["keyword_candidates"] = len(keyword_hits)

        reranked = False
        if rerank and merged:
            final_hits, reranked, reranker_note = safe_rerank(
                reranker=self._reranker,
                query=query,
                chunks=merged,
                top_k=top_k,
            )
            if reranker_note:
                diagnostics["reranker"] = reranker_note
        else:
            final_hits = merged[:top_k]

        duration_ms = max(0, int((time.perf_counter() - started) * 1000))
        return SearchResultBundle(
            results=final_hits,
            embedding_model=resolved_model,
            embedding_dimensions=resolved_dims,
            duration_ms=duration_ms,
            mode_requested=mode,
            mode_used=mode_used,
            reranked=reranked,
            insufficient_evidence=len(final_hits) == 0,
            diagnostics=diagnostics,
        )
