"""Pydantic schemas for provider health and installed model listings."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class ProviderStatusResponse(BaseModel):
    """Connectivity status for a configured model provider."""

    provider: str
    status: Literal["connected", "disconnected"]
    version: str | None = None


class InstalledModelResponse(BaseModel):
    """Metadata describing a model installed on the provider."""

    name: str
    tag: str | None = None
    size_bytes: int | None = None
    modified_at: datetime | None = None


class InstalledModelsResponse(BaseModel):
    """List of models currently installed on the provider."""

    provider: str
    models: list[InstalledModelResponse]
