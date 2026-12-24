"""Deterministic tests for the embedding provider abstraction and OllamaEmbeddingProvider."""

from __future__ import annotations

import json
import math

import httpx
import pytest

from app.embeddings.base import (
    EmbeddingModelNotFoundError,
    EmbeddingResponseError,
    EmbeddingTimeoutError,
    EmbeddingUnavailableError,
    validate_vectors,
)
from app.embeddings.ollama import OllamaEmbeddingProvider


def test_validate_vectors_accepts_valid_vectors() -> None:
    vectors = validate_vectors(
        [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]],
        expected_count=2,
        expected_dimensions=3,
    )
    assert vectors == ((0.1, 0.2, 0.3), (0.4, 0.5, 0.6))


def test_validate_vectors_rejects_count_mismatch() -> None:
    with pytest.raises(EmbeddingResponseError, match="Expected 2"):
        validate_vectors([[0.1, 0.2]], expected_count=2, expected_dimensions=2)


def test_validate_vectors_rejects_dimension_mismatch() -> None:
    with pytest.raises(EmbeddingResponseError, match="dimension mismatch"):
        validate_vectors([[0.1, 0.2, 0.3]], expected_count=1, expected_dimensions=4)


def test_validate_vectors_rejects_non_finite_and_bool_values() -> None:
    with pytest.raises(EmbeddingResponseError, match="non-finite"):
        validate_vectors([[math.nan, 0.1]], expected_count=1, expected_dimensions=2)
    with pytest.raises(EmbeddingResponseError, match="non-finite"):
        validate_vectors([[math.inf, 0.1]], expected_count=1, expected_dimensions=2)
    with pytest.raises(EmbeddingResponseError, match="non-numeric"):
        validate_vectors([[True, 0.1]], expected_count=1, expected_dimensions=2)  # type: ignore[list-item]


async def test_ollama_embedding_health_connected_and_model_check() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.25"})
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={"models": [{"name": "nomic-embed-text:latest"}, {"name": "phi3:mini"}]},
            )
        return httpx.Response(404)

    provider = OllamaEmbeddingProvider(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        dimensions=4,
        transport=httpx.MockTransport(handler),
    )
    try:
        health = await provider.check_health()
        assert health.status == "connected"
        assert health.model_available is True
        assert health.version == "0.40.25"
        assert health.dimensions == 4
    finally:
        await provider.close()


async def test_ollama_embedding_health_missing_model() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.25"})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "phi3:mini"}]})
        return httpx.Response(404)

    provider = OllamaEmbeddingProvider(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        dimensions=4,
        transport=httpx.MockTransport(handler),
    )
    try:
        health = await provider.check_health()
        assert health.status == "connected"
        assert health.model_available is False
    finally:
        await provider.close()


async def test_ollama_embedding_health_unreachable() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    provider = OllamaEmbeddingProvider(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        dimensions=4,
        transport=httpx.MockTransport(handler),
    )
    try:
        health = await provider.check_health()
        assert health.status == "disconnected"
        assert health.model_available is False
        assert health.version is None
    finally:
        await provider.close()


async def test_ollama_embed_texts_batch_and_query() -> None:
    seen_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        body = json.loads(request.content.decode("utf-8"))
        seen_payloads.append(body)
        inputs = body["input"]
        embeddings = [[float(i + 1), 0.5, 0.25, 0.0] for i in range(len(inputs))]
        return httpx.Response(
            200,
            json={
                "model": "nomic-embed-text",
                "embeddings": embeddings,
                "total_duration": 15_000_000,
            },
        )

    provider = OllamaEmbeddingProvider(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        dimensions=4,
        transport=httpx.MockTransport(handler),
    )
    try:
        empty_res = await provider.embed_texts([])
        assert empty_res.embeddings == ()

        batch_res = await provider.embed_texts(["alpha", "beta"])
        assert batch_res.model == "nomic-embed-text"
        assert batch_res.dimensions == 4
        assert len(batch_res.embeddings) == 2
        assert batch_res.total_duration_ms == 15

        query_res = await provider.embed_query("alpha")
        assert len(query_res.embeddings) == 1
        assert seen_payloads[0] == {"model": "nomic-embed-text", "input": ["alpha", "beta"]}
        assert seen_payloads[1] == {"model": "nomic-embed-text", "input": ["alpha"]}
    finally:
        await provider.close()


async def test_ollama_embed_missing_model_404_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'nomic-embed-text' not found"})

    provider = OllamaEmbeddingProvider(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        dimensions=4,
        transport=httpx.MockTransport(handler),
    )
    try:
        with pytest.raises(EmbeddingModelNotFoundError, match="not installed"):
            await provider.embed_query("hello")
    finally:
        await provider.close()


async def test_ollama_embed_timeout_and_unavailable_and_malformed() -> None:
    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    provider = OllamaEmbeddingProvider(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        dimensions=4,
        transport=httpx.MockTransport(timeout_handler),
    )
    try:
        with pytest.raises(EmbeddingTimeoutError):
            await provider.embed_query("hello")
    finally:
        await provider.close()

    def connect_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    provider = OllamaEmbeddingProvider(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        dimensions=4,
        transport=httpx.MockTransport(connect_handler),
    )
    try:
        with pytest.raises(EmbeddingUnavailableError):
            await provider.embed_query("hello")
    finally:
        await provider.close()

    def malformed_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": "shape"})

    provider = OllamaEmbeddingProvider(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        dimensions=4,
        transport=httpx.MockTransport(malformed_handler),
    )
    try:
        with pytest.raises(EmbeddingResponseError, match="Malformed"):
            await provider.embed_query("hello")
    finally:
        await provider.close()

    def non_json_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>oops</html>")

    provider = OllamaEmbeddingProvider(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        dimensions=4,
        transport=httpx.MockTransport(non_json_handler),
    )
    try:
        with pytest.raises(EmbeddingResponseError, match="non-JSON"):
            await provider.embed_query("hello")
    finally:
        await provider.close()

    def wrong_dim_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[1.0, 2.0]]})

    provider = OllamaEmbeddingProvider(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        dimensions=4,
        transport=httpx.MockTransport(wrong_dim_handler),
    )
    try:
        with pytest.raises(EmbeddingResponseError, match="dimension mismatch"):
            await provider.embed_query("hello")
    finally:
        await provider.close()

    def http_500_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "secret internal stack trace"})

    provider = OllamaEmbeddingProvider(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        dimensions=4,
        transport=httpx.MockTransport(http_500_handler),
    )
    try:
        with pytest.raises(EmbeddingResponseError) as exc_info:
            await provider.embed_query("hello")
        assert "secret internal stack trace" not in str(exc_info.value)
        assert "HTTP 500" in str(exc_info.value)
    finally:
        await provider.close()
