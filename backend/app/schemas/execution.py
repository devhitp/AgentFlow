"""Pydantic schemas for agent execution requests, results, and history."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.execution import ExecutionStatus

MAX_RUN_MESSAGE_LENGTH = 16000


class AgentRunRequest(BaseModel):
    """Payload for executing an owned agent with a single user message."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=MAX_RUN_MESSAGE_LENGTH)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty")
        return cleaned


class AgentRunResponse(BaseModel):
    """Response returned after a completed agent execution."""

    execution_id: UUID
    agent_id: UUID
    status: ExecutionStatus
    response: str | None
    model_name: str
    provider: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_duration_ms: int | None = None
    created_at: datetime
    completed_at: datetime | None = None


class ExecutionResponse(BaseModel):
    """Public representation of a persisted agent execution record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_id: UUID
    owner_id: UUID
    input_message: str
    output_message: str | None
    model_name: str
    provider: str
    status: ExecutionStatus
    error_code: str | None
    error_message: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_duration_ms: int | None
    created_at: datetime
    completed_at: datetime | None


class ExecutionListResponse(BaseModel):
    """Paginated list of persisted agent execution records."""

    items: list[ExecutionResponse]
    total: int
    limit: int
    offset: int
