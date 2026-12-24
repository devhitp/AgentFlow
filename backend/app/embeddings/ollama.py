"""Ollama embedding provider using the native POST /api/embed API."""

from __future__ import annotations

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.embeddings.base import (
    EmbeddingError,
    EmbeddingModelNotFoundError,
    EmbeddingResponseError,
    EmbeddingTimeoutError,
    EmbeddingUnavailableError,
    validate_vectors,
)
from app.embeddings.schemas import (
    EmbeddingBatchResult,
    EmbeddingModelInfo,
    EmbeddingProviderStatus,
)


class _OllamaEmbedResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    model: str | None = None
    embeddings: list[list[float]]
    total_duration: int | None = None


class _OllamaTagsResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    models: list[dict[str, object]] = []


class _OllamaVersionResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    version: str


def _model_matches(configured: str, installed: str) -> bool:
    req = configured.strip().lower()
    inst = installed.strip().lower()
    return req == inst or (":" not in req and inst == f"{req}:latest")


class OllamaEmbeddingProvider:
    """EmbeddingProvider backed by Ollama's native /api/embed batch endpoint."""

    provider_id = "ollama"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        dimensions: int,
        timeout_seconds: float = 60.0,
        connect_timeout_seconds: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._model = model.strip()
        self._dimensions = dimensions
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout=timeout_seconds, connect=connect_timeout_seconds),
            follow_redirects=False,
            transport=transport,
        )

    def get_model_info(self) -> EmbeddingModelInfo:
        return EmbeddingModelInfo(
            provider=self.provider_id,
            model=self._model,
            dimensions=self._dimensions,
        )

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, object] | None = None,
        not_found_as_model_error: bool = False,
    ) -> object:
        try:
            response = await self._client.request(method, path, json=json_body)
        except httpx.TimeoutException as exc:
            raise EmbeddingTimeoutError("Ollama embedding request timed out") from exc
        except httpx.RequestError as exc:
            raise EmbeddingUnavailableError("Ollama embedding service is unreachable") from exc

        if response.status_code == 404 and not_found_as_model_error:
            raise EmbeddingModelNotFoundError(
                f"Embedding model '{self._model}' is not installed locally. "
                f"Run 'ollama pull {self._model}' before ingesting or searching documents."
            )
        if response.status_code >= 400:
            raise EmbeddingResponseError(
                f"Ollama embedding endpoint returned an error (HTTP {response.status_code})"
            )

        try:
            return response.json()
        except ValueError as exc:
            raise EmbeddingResponseError("Ollama returned non-JSON embedding content") from exc

    async def list_models(self) -> list[str]:
        data = await self._request_json("GET", "/api/tags")
        try:
            parsed = _OllamaTagsResponse.model_validate(data)
        except ValidationError as exc:
            raise EmbeddingResponseError("Malformed Ollama tags response") from exc

        names: list[str] = []
        for entry in parsed.models:
            name = entry.get("name") or entry.get("model")
            if isinstance(name, str) and name.strip():
                names.append(name.strip())
        return names

    async def check_health(self) -> EmbeddingProviderStatus:
        try:
            version_data = await self._request_json("GET", "/api/version")
            version_parsed = _OllamaVersionResponse.model_validate(version_data)
            installed = await self.list_models()
            available = any(_model_matches(self._model, name) for name in installed)
            return EmbeddingProviderStatus(
                provider=self.provider_id,
                status="connected",
                model=self._model,
                dimensions=self._dimensions,
                model_available=available,
                version=version_parsed.version,
            )
        except (EmbeddingError, ValidationError):
            return EmbeddingProviderStatus(
                provider=self.provider_id,
                status="disconnected",
                model=self._model,
                dimensions=self._dimensions,
                model_available=False,
                version=None,
            )

    async def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult:
        if not texts:
            return EmbeddingBatchResult(
                model=self._model,
                dimensions=self._dimensions,
                embeddings=(),
                total_duration_ms=0,
            )

        data = await self._request_json(
            "POST",
            "/api/embed",
            json_body={
                "model": self._model,
                "input": texts,
            },
            not_found_as_model_error=True,
        )
        try:
            parsed = _OllamaEmbedResponse.model_validate(data)
        except ValidationError as exc:
            raise EmbeddingResponseError("Malformed Ollama embedding response") from exc

        vectors = validate_vectors(
            parsed.embeddings,
            expected_count=len(texts),
            expected_dimensions=self._dimensions,
        )
        duration_ms: int | None = None
        if parsed.total_duration is not None and parsed.total_duration >= 0:
            duration_ms = parsed.total_duration // 1_000_000

        return EmbeddingBatchResult(
            model=parsed.model or self._model,
            dimensions=self._dimensions,
            embeddings=vectors,
            total_duration_ms=duration_ms,
        )

    async def embed_query(self, query: str) -> EmbeddingBatchResult:
        return await self.embed_texts([query])

    async def close(self) -> None:
        await self._client.aclose()
