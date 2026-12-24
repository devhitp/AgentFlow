"""Pydantic schemas for persistent agent memory."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.agent_memory import MemoryType

MAX_MEMORY_CONTENT_LENGTH = 4000


class MemoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_type: MemoryType = "fact"
    content: str = Field(min_length=1, max_length=MAX_MEMORY_CONTENT_LENGTH)
    metadata_json: dict[str, Any] | None = None
    is_active: bool = True

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Memory content cannot be empty")
        return cleaned


class MemoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_type: MemoryType | None = None
    content: str | None = Field(default=None, min_length=1, max_length=MAX_MEMORY_CONTENT_LENGTH)
    metadata_json: dict[str, Any] | None = None
    is_active: bool | None = None

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Memory content cannot be empty")
        return cleaned


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    agent_id: UUID
    memory_type: MemoryType
    content: str
    metadata_json: dict[str, Any] | None = None
    embedding_model: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class MemoryListResponse(BaseModel):
    items: list[MemoryResponse]
    total: int
    limit: int
    offset: int
