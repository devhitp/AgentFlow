"""Pydantic schemas for agent execution requests, results, tool calls, and history."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.execution import ExecutionStatus
from app.tools.schemas import ToolCallStatus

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


class ToolCallResponse(BaseModel):
    """Public audit representation of a single tool call during an execution."""

    id: UUID
    round_number: int
    sequence_number: int
    tool_name: str
    arguments: dict[str, Any] | list[Any] | str | None
    status: ToolCallStatus
    output: dict[str, Any] | list[Any] | str | None = None
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int | None = None
    created_at: datetime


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
    tool_calls: list[ToolCallResponse] = Field(default_factory=list)
    tool_call_count: int = 0
    total_tool_duration_ms: int = 0
    created_at: datetime
    completed_at: datetime | None = None


class ExecutionResponse(BaseModel):
    """Public representation of a persisted agent execution record."""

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
    tool_calls: list[ToolCallResponse] = Field(default_factory=list)
    tool_call_count: int = 0
    total_tool_duration_ms: int = 0
    created_at: datetime
    completed_at: datetime | None


class ExecutionListResponse(BaseModel):
    """Paginated list of persisted agent execution records."""

    items: list[ExecutionResponse]
    total: int
    limit: int
    offset: int
