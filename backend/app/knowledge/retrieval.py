"""Reusable semantic retrieval backed by PostgreSQL pgvector cosine similarity."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.embeddings.base import EmbeddingError, EmbeddingProvider
from app.knowledge.ranking import RetrievedChunk
from app.models.document_chunk import DocumentChunk
from app.models.knowledge_document import KnowledgeDocument


@dataclass(frozen=True, slots=True)
class SearchResultBundle:
    """Retrieved chunks plus embedding metadata and timing."""

    results: list[RetrievedChunk]
    embedding_model: str
    embedding_dimensions: int
    duration_ms: int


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


class PgVectorRetrievalRepository:
    """Real PostgreSQL pgvector cosine-distance retrieval repository.

    Never fabricates similarity search on SQLite: raises an explicit 501 error if
    invoked against a non-PostgreSQL dialect.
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


class KnowledgeRetrievalService:
    """Coordinates query embedding generation, compatibility checks, and vector search."""

    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider,
        repository: VectorRetrievalRepository,
    ) -> None:
        self._embedding_provider = embedding_provider
        self._repository = repository

    async def retrieve(
        self,
        *,
        owner_id: UUID,
        knowledge_base_ids: list[UUID],
        query: str,
        top_k: int = 5,
        similarity_threshold: float = 0.25,
    ) -> SearchResultBundle:
        if not knowledge_base_ids:
            info = self._embedding_provider.get_model_info()
            return SearchResultBundle(
                results=[],
                embedding_model=info.model,
                embedding_dimensions=info.dimensions,
                duration_ms=0,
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
        try:
            embedded = await self._embedding_provider.embed_query(query)
        except EmbeddingError as exc:
            raise AppError(exc.message, code=exc.code, status_code=exc.status_code) from exc

        if embedded.dimensions != info.dimensions:
            raise AppError(
                "Embedding dimension mismatch detected during retrieval.",
                code="embedding_dimension_mismatch",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        results = await self._repository.search_chunks(
            owner_id=owner_id,
            knowledge_base_ids=knowledge_base_ids,
            query_vector=list(embedded.embeddings[0]),
            embedding_model=embedded.model,
            embedding_dimensions=embedded.dimensions,
            top_k=top_k,
            similarity_threshold=similarity_threshold,
        )
        duration_ms = max(0, int((time.perf_counter() - started) * 1000))
        return SearchResultBundle(
            results=results,
            embedding_model=embedded.model,
            embedding_dimensions=embedded.dimensions,
            duration_ms=duration_ms,
        )
