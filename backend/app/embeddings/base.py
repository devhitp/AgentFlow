"""Embedding provider protocol and typed error hierarchy."""

from __future__ import annotations

import math
from typing import Protocol

from fastapi import status

from app.embeddings.schemas import (
    EmbeddingBatchResult,
    EmbeddingModelInfo,
    EmbeddingProviderStatus,
)


class EmbeddingError(Exception):
    """Base error raised by embedding providers or vector validation."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "embedding_error",
        status_code: int = status.HTTP_502_BAD_GATEWAY,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class EmbeddingUnavailableError(EmbeddingError):
    """Raised when the embedding service cannot be reached."""

    def __init__(self, message: str = "Embedding provider service is unavailable") -> None:
        super().__init__(
            message,
            code="embedding_provider_unavailable",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class EmbeddingModelNotFoundError(EmbeddingError):
    """Raised when the configured embedding model is not installed locally."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="embedding_model_not_available",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class EmbeddingTimeoutError(EmbeddingError):
    """Raised when an embedding request exceeds its configured timeout."""

    def __init__(self, message: str = "Embedding provider request timed out") -> None:
        super().__init__(
            message,
            code="embedding_timeout",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        )


class EmbeddingResponseError(EmbeddingError):
    """Raised when an embedding response is malformed, wrong-sized, or non-finite."""

    def __init__(self, message: str = "Embedding provider returned an invalid response") -> None:
        super().__init__(
            message,
            code="embedding_invalid_response",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )


def validate_vectors(
    raw_vectors: list[list[float]],
    *,
    expected_count: int,
    expected_dimensions: int,
) -> tuple[tuple[float, ...], ...]:
    """Validate count, dimensionality, and finiteness of every embedding vector."""
    if len(raw_vectors) != expected_count:
        raise EmbeddingResponseError(
            f"Expected {expected_count} embedding vectors, received {len(raw_vectors)}"
        )

    validated: list[tuple[float, ...]] = []
    for vec in raw_vectors:
        if not isinstance(vec, list) or len(vec) != expected_dimensions:
            actual = len(vec) if isinstance(vec, list) else -1
            raise EmbeddingResponseError(
                f"Embedding dimension mismatch: expected {expected_dimensions}, got {actual}"
            )
        converted: list[float] = []
        for component in vec:
            if isinstance(component, bool) or not isinstance(component, (int, float)):
                raise EmbeddingResponseError("Embedding vector contains non-numeric values")
            value = float(component)
            if not math.isfinite(value):
                raise EmbeddingResponseError("Embedding vector contains non-finite values")
            converted.append(value)
        validated.append(tuple(converted))
    return tuple(validated)


class EmbeddingProvider(Protocol):
    """Async interface implemented by embedding providers."""

    async def check_health(self) -> EmbeddingProviderStatus:
        """Probe provider reachability and configured embedding model availability."""
        ...

    def get_model_info(self) -> EmbeddingModelInfo:
        """Return configured embedding provider, model identity, and dimensions."""
        ...

    async def list_models(self) -> list[str]:
        """Return installed model identifiers from the provider."""
        ...

    async def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult:
        """Generate validated embeddings for a batch of input texts."""
        ...

    async def embed_query(self, query: str) -> EmbeddingBatchResult:
        """Generate a validated embedding vector for a single search query."""
        ...

    async def close(self) -> None:
        """Release underlying HTTP client resources cleanly."""
        ...
