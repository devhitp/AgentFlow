"""Local-first optional reranking abstraction with graceful fallback."""

from __future__ import annotations

import re
from typing import Protocol

from app.knowledge.ranking import RetrievedChunk

_WORD_RE = re.compile(r"[a-z0-9]{2,}")


def tokenize_terms(text: str) -> list[str]:
    """Lowercase alphanumeric tokenization for lexical retrieval & reranking."""
    return _WORD_RE.findall(text.lower())


class Reranker(Protocol):
    """Protocol for optional post-retrieval chunk rerankers."""

    name: str

    def rerank(
        self,
        *,
        query: str,
        chunks: list[RetrievedChunk],
        top_k: int,
    ) -> list[RetrievedChunk]: ...


class LexicalOverlapReranker:
    """Zero-dependency local reranker combining base score, term overlap, and phrase match."""

    name = "lexical_overlap_v1"

    def rerank(
        self,
        *,
        query: str,
        chunks: list[RetrievedChunk],
        top_k: int,
    ) -> list[RetrievedChunk]:
        if not chunks:
            return []
        query_norm = " ".join(query.lower().split())
        query_terms = set(tokenize_terms(query))
        if not query_terms:
            return chunks[:top_k]

        scored: list[tuple[float, RetrievedChunk]] = []
        for chunk in chunks:
            doc_lower = chunk.text.lower()
            doc_terms = set(tokenize_terms(doc_lower))
            overlap = len(query_terms & doc_terms) / len(query_terms)
            phrase_boost = 0.25 if (len(query_norm) >= 4 and query_norm in doc_lower) else 0.0
            title_boost = 0.1 if (query_terms & set(tokenize_terms(chunk.source_filename))) else 0.0
            combined = 0.45 * min(1.0, max(0.0, chunk.similarity_score)) + 0.55 * min(
                1.0, overlap + phrase_boost + title_boost
            )
            scored.append(
                (
                    combined,
                    RetrievedChunk(
                        chunk_id=chunk.chunk_id,
                        document_id=chunk.document_id,
                        knowledge_base_id=chunk.knowledge_base_id,
                        source_filename=chunk.source_filename,
                        page_number=chunk.page_number,
                        chunk_index=chunk.chunk_index,
                        text=chunk.text,
                        similarity_score=round(combined, 4),
                    ),
                )
            )

        scored.sort(key=lambda item: (-item[0], item[1].chunk_index))
        return [item[1] for item in scored[:top_k]]


def safe_rerank(
    *,
    reranker: Reranker | None,
    query: str,
    chunks: list[RetrievedChunk],
    top_k: int,
) -> tuple[list[RetrievedChunk], bool, str | None]:
    """Run optional reranker, falling back cleanly to input ordering on any failure."""
    if reranker is None or not chunks:
        return chunks[:top_k], False, None
    try:
        return reranker.rerank(query=query, chunks=chunks, top_k=top_k), True, reranker.name
    except Exception:
        return chunks[:top_k], False, "reranker_fallback"
