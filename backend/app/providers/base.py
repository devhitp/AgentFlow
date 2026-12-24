"""Provider abstraction layer and shared typed contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from fastapi import status

ProviderHealthState = Literal["connected", "disconnected"]


class ProviderError(Exception):
    """Base error raised by model provider implementations."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "provider_error",
        status_code: int = status.HTTP_502_BAD_GATEWAY,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class ProviderUnavailableError(ProviderError):
    """Raised when a model provider service cannot be reached."""

    def __init__(self, message: str = "Model provider service is unavailable") -> None:
        super().__init__(
            message,
            code="provider_unavailable",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class ProviderTimeoutError(ProviderError):
    """Raised when a model provider request exceeds its timeout."""

    def __init__(self, message: str = "Model provider request timed out") -> None:
        super().__init__(
            message,
            code="provider_timeout",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        )


class ProviderModelNotFoundError(ProviderError):
    """Raised when a requested model is not installed or available."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="model_not_available",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ProviderResponseError(ProviderError):
    """Raised when a provider returns an HTTP error or malformed payload."""

    def __init__(self, message: str = "Model provider returned an invalid response") -> None:
        super().__init__(
            message,
            code="provider_invalid_response",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )


@dataclass(frozen=True, slots=True)
class ProviderStatus:
    """Structured connectivity status returned by a provider health probe."""

    provider: str
    status: ProviderHealthState
    version: str | None = None


@dataclass(frozen=True, slots=True)
class InstalledModel:
    """Normalized metadata for a locally installed model."""

    name: str
    tag: str | None = None
    size_bytes: int | None = None
    modified_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ChatGenerationRequest:
    """Provider-agnostic chat generation request."""

    model: str
    system_prompt: str
    user_message: str
    temperature: float
    max_tokens: int


@dataclass(frozen=True, slots=True)
class ChatGenerationResult:
    """Provider-agnostic chat generation result and optional token/timing metadata."""

    response: str
    model_name: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_duration_ms: int | None = None


class ModelProvider(Protocol):
    """Async interface implemented by concrete LLM providers."""

    async def check_health(self) -> ProviderStatus:
        """Probe provider reachability and version without raising on disconnection."""
        ...

    async def list_models(self) -> list[InstalledModel]:
        """Return installed models available on the provider."""
        ...

    async def is_model_available(self, model_name: str) -> bool:
        """Return True if the configured model is currently installed."""
        ...

    async def generate_chat(self, request: ChatGenerationRequest) -> ChatGenerationResult:
        """Generate a single non-streaming assistant response."""
        ...

    async def close(self) -> None:
        """Release underlying HTTP/client resources cleanly."""
        ...
