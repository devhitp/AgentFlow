"""Deterministic RAG retrieval & lexical grounding evaluation metrics.

Metrics are computed directly from supplied ground truth and retrieved text —
no scores are fabricated or simulated. Lexical grounding metrics are explicitly
labeled as token-overlap estimates rather than neural NLI entailment.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.knowledge.ranking import RetrievedChunk
from app.knowledge.reranker import tokenize_terms

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "that",
        "this",
        "with",
        "from",
        "are",
        "was",
        "were",
        "have",
        "has",
        "had",
        "not",
        "but",
        "you",
        "your",
        "can",
        "will",
        "into",
        "about",
        "there",
        "their",
        "which",
        "what",
        "when",
        "where",
        "how",
        "who",
    }
)


def _content_terms(text: str) -> set[str]:
    return {t for t in tokenize_terms(text) if t not in _STOPWORDS and len(t) > 2}


def compute_rag_metrics(
    *,
    retrieved: list[RetrievedChunk],
    relevant_chunk_ids: list[UUID] | None = None,
    relevant_document_ids: list[UUID] | None = None,
    expected_answer: str | None = None,
    generated_answer: str | None = None,
) -> dict[str, Any]:
    """Compute real P@K, R@K, MRR, context term coverage, and lexical faithfulness."""
    k = len(retrieved)
    precision_at_k: float | None = None
    recall_at_k: float | None = None
    mrr: float | None = None

    rel_chunks = set(relevant_chunk_ids or [])
    rel_docs = set(relevant_document_ids or [])

    if rel_chunks:
        hits = [idx + 1 for idx, r in enumerate(retrieved) if r.chunk_id in rel_chunks]
        precision_at_k = round(len(hits) / k, 4) if k > 0 else 0.0
        recall_at_k = round(len(hits) / len(rel_chunks), 4)
        mrr = round(1.0 / hits[0], 4) if hits else 0.0
    elif rel_docs:
        seen_rel_docs: set[UUID] = set()
        first_rank: int | None = None
        relevant_positions = 0
        for idx, r in enumerate(retrieved):
            if r.document_id in rel_docs:
                relevant_positions += 1
                seen_rel_docs.add(r.document_id)
                if first_rank is None:
                    first_rank = idx + 1
        precision_at_k = round(relevant_positions / k, 4) if k > 0 else 0.0
        recall_at_k = round(len(seen_rel_docs) / len(rel_docs), 4)
        mrr = round(1.0 / first_rank, 4) if first_rank is not None else 0.0

    context_terms = _content_terms(" ".join(r.text for r in retrieved))
    context_term_coverage: float | None = None
    if expected_answer and expected_answer.strip():
        exp_terms = _content_terms(expected_answer)
        if exp_terms:
            context_term_coverage = round(len(exp_terms & context_terms) / len(exp_terms), 4)

    answer_faithfulness_lexical: float | None = None
    if generated_answer and generated_answer.strip():
        ans_terms = _content_terms(generated_answer)
        if ans_terms:
            answer_faithfulness_lexical = round(len(ans_terms & context_terms) / len(ans_terms), 4)

    return {
        "k": k,
        "precision_at_k": precision_at_k,
        "recall_at_k": recall_at_k,
        "mrr": mrr,
        "context_term_coverage": context_term_coverage,
        "answer_faithfulness_lexical": answer_faithfulness_lexical,
        "metric_notes": (
            "context_term_coverage and answer_faithfulness_lexical are deterministic "
            "stopword-filtered token-overlap estimates (not neural NLI entailment)."
        ),
    }
