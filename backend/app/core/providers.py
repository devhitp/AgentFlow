"""Modular model provider registry and validation constants.

Sprint 2 supports Ollama as the initial local provider without invoking external APIs.
Additional providers can be registered here in later sprints without modifying CRUD routes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

AgentProvider = Literal["ollama"]


@dataclass(frozen=True, slots=True)
class ProviderSpec:
    """Static metadata describing a supported model provider."""

    id: AgentProvider
    label: str
    default_model: str
    suggested_models: tuple[str, ...]
    supports_local: bool = True


SUPPORTED_PROVIDERS: dict[AgentProvider, ProviderSpec] = {
    "ollama": ProviderSpec(
        id="ollama",
        label="Ollama",
        default_model="llama3.2",
        suggested_models=("llama3.2", "qwen2.5-coder", "mistral", "deepseek-r1"),
        supports_local=True,
    ),
}


def get_supported_provider_ids() -> tuple[str, ...]:
    """Return the tuple of currently supported provider identifiers."""
    return tuple(SUPPORTED_PROVIDERS.keys())
