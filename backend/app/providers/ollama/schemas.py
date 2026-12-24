"""Typed Pydantic schemas for Ollama's documented native HTTP API.

Reference: https://docs.ollama.com/api
- GET  /api/version
- GET  /api/tags
- POST /api/chat
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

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


class OllamaChatMessage(BaseModel):
    """Single message object in Ollama /api/chat requests and responses."""

    model_config = ConfigDict(extra="ignore")

    role: Literal["system", "user", "assistant", "tool"]
    content: str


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


class OllamaChatResponse(BaseModel):
    """Non-streaming response payload returned by POST /api/chat."""

    model_config = ConfigDict(extra="ignore")

    model: str
    message: OllamaChatMessage
    done: bool = True
    total_duration: int | None = None
    prompt_eval_count: int | None = None
    eval_count: int | None = None
