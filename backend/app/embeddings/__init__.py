"""Embedding provider abstraction and Ollama implementation."""

from app.embeddings.base import (
    EmbeddingError,
    EmbeddingModelNotFoundError,
    EmbeddingProvider,
    EmbeddingResponseError,
    EmbeddingTimeoutError,
    EmbeddingUnavailableError,
    validate_vectors,
)
from app.embeddings.ollama import OllamaEmbeddingProvider
from app.embeddings.registry import build_embedding_provider
from app.embeddings.schemas import (
    EmbeddingBatchResult,
    EmbeddingModelInfo,
    EmbeddingProviderStatus,
)

__all__ = [
    "EmbeddingBatchResult",
    "EmbeddingError",
    "EmbeddingModelInfo",
    "EmbeddingModelNotFoundError",
    "EmbeddingProvider",
    "EmbeddingProviderStatus",
    "EmbeddingResponseError",
    "EmbeddingTimeoutError",
    "EmbeddingUnavailableError",
    "OllamaEmbeddingProvider",
    "build_embedding_provider",
    "validate_vectors",
]
