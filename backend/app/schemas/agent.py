"""Pydantic schemas for agent creation, updates, and API responses."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.providers import AgentProvider
from app.models.agent import (
    MAX_AGENT_NAME_LENGTH,
    MAX_MAX_TOKENS,
    MAX_MODEL_NAME_LENGTH,
    MAX_TEMPERATURE,
    MIN_MAX_TOKENS,
    MIN_TEMPERATURE,
)

MAX_DESCRIPTION_LENGTH = 2000
MAX_SYSTEM_PROMPT_LENGTH = 16000


def _strip_required_text(value: str, field_label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_label} cannot be empty")
    return cleaned


def _normalize_optional_description(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class AgentCreate(BaseModel):
    """Validated payload for creating a new agent configuration."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=MAX_AGENT_NAME_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_LENGTH)
    system_prompt: str = Field(min_length=1, max_length=MAX_SYSTEM_PROMPT_LENGTH)
    provider: AgentProvider = "ollama"
    model_name: str = Field(min_length=1, max_length=MAX_MODEL_NAME_LENGTH)
    temperature: float = Field(default=0.7, ge=MIN_TEMPERATURE, le=MAX_TEMPERATURE)
    max_tokens: int = Field(default=2048, ge=MIN_MAX_TOKENS, le=MAX_MAX_TOKENS)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return _strip_required_text(value, "Agent name")

    @field_validator("system_prompt")
    @classmethod
    def validate_system_prompt(cls, value: str) -> str:
        return _strip_required_text(value, "System prompt")

    @field_validator("model_name")
    @classmethod
    def validate_model_name(cls, value: str) -> str:
        return _strip_required_text(value, "Model name")

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return _normalize_optional_description(value)

    @field_validator("provider", mode="before")
    @classmethod
    def normalize_provider(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class AgentUpdate(BaseModel):
    """Validated partial payload for updating an existing agent configuration."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=MAX_AGENT_NAME_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_LENGTH)
    system_prompt: str | None = Field(
        default=None, min_length=1, max_length=MAX_SYSTEM_PROMPT_LENGTH
    )
    provider: AgentProvider | None = None
    model_name: str | None = Field(default=None, min_length=1, max_length=MAX_MODEL_NAME_LENGTH)
    temperature: float | None = Field(default=None, ge=MIN_TEMPERATURE, le=MAX_TEMPERATURE)
    max_tokens: int | None = Field(default=None, ge=MIN_MAX_TOKENS, le=MAX_MAX_TOKENS)
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required_text(value, "Agent name")

    @field_validator("system_prompt")
    @classmethod
    def validate_system_prompt(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required_text(value, "System prompt")

    @field_validator("model_name")
    @classmethod
    def validate_model_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required_text(value, "Model name")

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return _normalize_optional_description(value)

    @field_validator("provider", mode="before")
    @classmethod
    def normalize_provider(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class AgentResponse(BaseModel):
    """Public representation of an agent configuration."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    system_prompt: str
    provider: AgentProvider
    model_name: str
    temperature: float
    max_tokens: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class AgentListResponse(BaseModel):
    """Paginated list response for the authenticated user's agents."""

    items: list[AgentResponse]
    total: int
    limit: int
    offset: int
