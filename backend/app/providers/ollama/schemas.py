"""Typed Pydantic schemas for Ollama's documented native HTTP API.

Reference: https://docs.ollama.com/api
- GET  /api/version
- GET  /api/tags
- POST /api/chat (with optional `tools` and `tool_calls`)
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class OllamaVersionResponse(BaseModel):
    """Response payload from GET /api/version."""

    model_config = ConfigDict(extra="ignore")

    version: str


class OllamaTagModel(BaseModel):
    """Single model entry returned by GET /api/tags."""

    model_config = ConfigDict(extra="ignore")

    name: str
    model: str | None = None
    size: int | None = None
    modified_at: datetime | None = None


class OllamaTagsResponse(BaseModel):
    """Response payload from GET /api/tags."""

    model_config = ConfigDict(extra="ignore")

    models: list[OllamaTagModel] = Field(default_factory=list)


class OllamaToolFunction(BaseModel):
    """Function schema definition sent to Ollama /api/chat."""

    name: str
    description: str
    parameters: dict[str, Any]


class OllamaTool(BaseModel):
    """Tool definition envelope expected by Ollama /api/chat."""

    type: Literal["function"] = "function"
    function: OllamaToolFunction


class OllamaToolCallFunction(BaseModel):
    """Function call requested by an assistant message from Ollama."""

    model_config = ConfigDict(extra="ignore")

    name: str
    arguments: dict[str, Any] | str | None = None


class OllamaToolCall(BaseModel):
    """Tool call wrapper inside an Ollama assistant message."""

    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    function: OllamaToolCallFunction


class OllamaChatMessage(BaseModel):
    """Single message object in Ollama /api/chat requests and responses."""

    model_config = ConfigDict(extra="ignore")

    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[OllamaToolCall] | None = None
    tool_name: str | None = None


class OllamaChatOptions(BaseModel):
    """Supported generation options passed to Ollama /api/chat."""

    temperature: float
    num_predict: int


class OllamaChatRequest(BaseModel):
    """Request payload sent to POST /api/chat."""

    model: str
    messages: list[OllamaChatMessage]
    stream: Literal[False] = False
    options: OllamaChatOptions
    tools: list[OllamaTool] | None = None
    format: Literal["json"] | dict[str, Any] | None = None


class OllamaChatResponse(BaseModel):
    """Non-streaming response payload returned by POST /api/chat."""

    model_config = ConfigDict(extra="ignore")

    model: str
    message: OllamaChatMessage
    done: bool = True
    total_duration: int | None = None
    prompt_eval_count: int | None = None
    eval_count: int | None = None
