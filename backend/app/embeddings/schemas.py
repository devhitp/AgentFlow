"""Typed contracts for embedding providers and normalized vector results."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

EmbeddingHealthState = Literal["connected", "disconnected"]


@dataclass(frozen=True, slots=True)
class EmbeddingProviderStatus:
    """Connectivity and model-availability status for an embedding provider."""

    provider: str
    status: EmbeddingHealthState
    model: str
    dimensions: int
    model_available: bool
    version: str | None = None


@dataclass(frozen=True, slots=True)
class EmbeddingModelInfo:
    """Static and runtime identity of an embedding model."""

    provider: str
    model: str
    dimensions: int


@dataclass(frozen=True, slots=True)
class EmbeddingBatchResult:
    """Validated embedding vectors returned from a provider."""

    model: str
    dimensions: int
    embeddings: tuple[tuple[float, ...], ...]
    total_duration_ms: int | None = None
