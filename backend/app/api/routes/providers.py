"""Model provider status and installed-model discovery API routes."""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, OllamaProviderDep
from app.core.errors import AppError
from app.providers.base import ProviderError
from app.schemas.provider import (
    InstalledModelResponse,
    InstalledModelsResponse,
    ProviderStatusResponse,
)

router = APIRouter(prefix="/providers/ollama", tags=["providers"])


@router.get(
    "/status",
    response_model=ProviderStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Check Ollama connectivity and version",
)
async def get_ollama_status(
    _current_user: CurrentUser,
    ollama_provider: OllamaProviderDep,
) -> ProviderStatusResponse:
    """Return structured connectivity status for the configured Ollama instance."""
    health = await ollama_provider.check_health()
    return ProviderStatusResponse(
        provider=health.provider,
        status=health.status,
        version=health.version,
    )


@router.get(
    "/models",
    response_model=InstalledModelsResponse,
    status_code=status.HTTP_200_OK,
    summary="List locally installed Ollama models",
)
async def list_ollama_models(
    _current_user: CurrentUser,
    ollama_provider: OllamaProviderDep,
) -> InstalledModelsResponse:
    """Retrieve installed models dynamically from the configured Ollama service."""
    try:
        models = await ollama_provider.list_models()
    except ProviderError as exc:
        raise AppError(exc.message, code=exc.code, status_code=exc.status_code) from exc

    return InstalledModelsResponse(
        provider="ollama",
        models=[
            InstalledModelResponse(
                name=model.name,
                tag=model.tag,
                size_bytes=model.size_bytes,
                modified_at=model.modified_at,
            )
            for model in models
        ],
    )
