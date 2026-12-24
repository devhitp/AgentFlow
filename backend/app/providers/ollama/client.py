"""Reusable asynchronous HTTP client for Ollama's native API."""

from __future__ import annotations

import httpx
from pydantic import ValidationError

from app.providers.base import (
    ProviderModelNotFoundError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderToolsNotSupportedError,
    ProviderUnavailableError,
)
from app.providers.ollama.schemas import (
    OllamaChatRequest,
    OllamaChatResponse,
    OllamaTagsResponse,
    OllamaVersionResponse,
)


class OllamaClient:
    """Async client owning a single reusable httpx.AsyncClient instance."""

    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float = 120.0,
        connect_timeout_seconds: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout=timeout_seconds, connect=connect_timeout_seconds),
            follow_redirects=False,
            transport=transport,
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
            raise ProviderTimeoutError("Ollama request timed out") from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError("Ollama service is unreachable") from exc

        if response.status_code == 404 and not_found_as_model_error:
            raise ProviderModelNotFoundError(
                "Configured model is not available in the local Ollama instance"
            )
        if response.status_code == 400 and not_found_as_model_error:
            try:
                err_payload = response.json()
            except ValueError:
                err_payload = None
            err_text = (
                str(err_payload.get("error", "")).lower() if isinstance(err_payload, dict) else ""
            )
            if "does not support tools" in err_text:
                raise ProviderToolsNotSupportedError()
        if response.status_code >= 400:
            raise ProviderResponseError(
                f"Ollama returned an error response (HTTP {response.status_code})"
            )

        try:
            return response.json()
        except ValueError as exc:
            raise ProviderResponseError("Ollama returned non-JSON response content") from exc

    async def get_version(self) -> OllamaVersionResponse:
        data = await self._request_json("GET", "/api/version")
        try:
            return OllamaVersionResponse.model_validate(data)
        except ValidationError as exc:
            raise ProviderResponseError("Malformed Ollama version response") from exc

    async def list_tags(self) -> OllamaTagsResponse:
        data = await self._request_json("GET", "/api/tags")
        try:
            return OllamaTagsResponse.model_validate(data)
        except ValidationError as exc:
            raise ProviderResponseError("Malformed Ollama models response") from exc

    async def chat(self, payload: OllamaChatRequest) -> OllamaChatResponse:
        data = await self._request_json(
            "POST",
            "/api/chat",
            json_body=payload.model_dump(mode="json", exclude_none=True),
            not_found_as_model_error=True,
        )
        try:
            parsed = OllamaChatResponse.model_validate(data)
        except ValidationError as exc:
            raise ProviderResponseError("Malformed Ollama chat response") from exc

        if parsed.message.role != "assistant":
            raise ProviderResponseError("Ollama chat response did not contain an assistant message")
        return parsed

    async def close(self) -> None:
        await self._client.aclose()
