"""Concrete Ollama implementation of the ModelProvider interface."""

from __future__ import annotations

from app.providers.base import (
    ChatGenerationRequest,
    ChatGenerationResult,
    InstalledModel,
    ProviderError,
    ProviderModelNotFoundError,
    ProviderStatus,
)
from app.providers.ollama.client import OllamaClient
from app.providers.ollama.schemas import (
    OllamaChatMessage,
    OllamaChatOptions,
    OllamaChatRequest,
)


def _split_model_name_and_tag(raw_name: str) -> tuple[str, str | None]:
    """Extract normalized model name and tag (if present)."""
    cleaned = raw_name.strip()
    if ":" in cleaned:
        _, tag = cleaned.rsplit(":", 1)
        return cleaned, tag or None
    return cleaned, None


def _matches_installed_model(requested: str, installed_name: str) -> bool:
    """Match exact name or implicit `:latest` tag for Ollama models."""
    req = requested.strip().lower()
    inst = installed_name.strip().lower()
    if req == inst:
        return True
    return ":" not in req and inst == f"{req}:latest"


class OllamaProvider:
    """ModelProvider implementation backed by a local Ollama instance."""

    provider_id = "ollama"

    def __init__(self, client: OllamaClient) -> None:
        self._client = client

    async def check_health(self) -> ProviderStatus:
        try:
            version_info = await self._client.get_version()
            return ProviderStatus(
                provider=self.provider_id,
                status="connected",
                version=version_info.version,
            )
        except ProviderError:
            return ProviderStatus(
                provider=self.provider_id,
                status="disconnected",
                version=None,
            )

    async def list_models(self) -> list[InstalledModel]:
        tags = await self._client.list_tags()
        models: list[InstalledModel] = []
        for entry in tags.models:
            name, tag = _split_model_name_and_tag(entry.name or entry.model or "")
            if not name:
                continue
            models.append(
                InstalledModel(
                    name=name,
                    tag=tag,
                    size_bytes=entry.size,
                    modified_at=entry.modified_at,
                )
            )
        return models

    async def is_model_available(self, model_name: str) -> bool:
        models = await self.list_models()
        return any(_matches_installed_model(model_name, model.name) for model in models)

    async def generate_chat(self, request: ChatGenerationRequest) -> ChatGenerationResult:
        if not request.model.strip():
            raise ProviderModelNotFoundError("Model name cannot be empty")

        payload = OllamaChatRequest(
            model=request.model.strip(),
            messages=[
                OllamaChatMessage(role="system", content=request.system_prompt),
                OllamaChatMessage(role="user", content=request.user_message),
            ],
            stream=False,
            options=OllamaChatOptions(
                temperature=request.temperature,
                num_predict=request.max_tokens,
            ),
        )
        result = await self._client.chat(payload)

        total_duration_ms: int | None = None
        if result.total_duration is not None and result.total_duration >= 0:
            total_duration_ms = result.total_duration // 1_000_000

        return ChatGenerationResult(
            response=result.message.content,
            model_name=result.model or request.model,
            prompt_tokens=result.prompt_eval_count,
            completion_tokens=result.eval_count,
            total_duration_ms=total_duration_ms,
        )

    async def close(self) -> None:
        await self._client.close()
