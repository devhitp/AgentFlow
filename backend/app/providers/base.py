"""Provider abstraction layer and shared typed contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

from fastapi import status

from app.tools.schemas import ToolCallRequest, ToolDefinition

ProviderHealthState = Literal["connected", "disconnected"]
ChatRole = Literal["system", "user", "assistant", "tool"]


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


class ProviderToolsNotSupportedError(ProviderError):
    """Raised when the configured model does not support native tool calling."""

    def __init__(
        self,
        message: str = (
            "The selected model does not support tool calling. "
            "Disable tools for this agent or switch to a tool-capable model."
        ),
    ) -> None:
        super().__init__(
            message,
            code="model_does_not_support_tools",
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
class ChatMessage:
    """Normalized conversation message supporting optional tool calls and tool outputs."""

    role: ChatRole
    content: str
    tool_calls: tuple[ToolCallRequest, ...] = ()
    tool_name: str | None = None


@dataclass(frozen=True, slots=True)
class ChatGenerationRequest:
    """Provider-agnostic chat generation request.

    Supports both Sprint 3 single-turn fields (`system_prompt`, `user_message`) and
    multi-message tool-calling conversations via `messages` + `tools`.
    """

    model: str
    system_prompt: str = ""
    user_message: str = ""
    temperature: float = 0.7
    max_tokens: int = 2048
    messages: tuple[ChatMessage, ...] | None = None
    tools: tuple[ToolDefinition, ...] = ()
    response_format: Literal["json"] | dict[str, Any] | None = None

    def resolved_messages(self) -> tuple[ChatMessage, ...]:
        if self.messages is not None:
            return self.messages
        return (
            ChatMessage(role="system", content=self.system_prompt),
            ChatMessage(role="user", content=self.user_message),
        )


@dataclass(frozen=True, slots=True)
class ChatGenerationResult:
    """Provider-agnostic chat generation result with optional tool calls and metadata."""

    response: str
    model_name: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_duration_ms: int | None = None
    tool_calls: tuple[ToolCallRequest, ...] = ()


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
