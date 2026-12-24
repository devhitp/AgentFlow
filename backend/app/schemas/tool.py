"""Pydantic schemas for tool registry discovery and per-agent tool configuration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.tools.schemas import ToolPermission


class ToolDefinitionResponse(BaseModel):
    """Public metadata for a registered tool."""

    name: str
    description: str
    input_schema: dict[str, Any]
    permission: ToolPermission
    timeout_seconds: float


class ToolListResponse(BaseModel):
    """List of all registered tools available on the platform."""

    items: list[ToolDefinitionResponse]


class AgentToolBindingItem(BaseModel):
    """Registered tool definition paired with an agent's current enablement state."""

    name: str
    description: str
    input_schema: dict[str, Any]
    permission: ToolPermission
    timeout_seconds: float
    enabled: bool
    updated_at: datetime | None = None


class AgentToolsResponse(BaseModel):
    """Tool configuration listing for an owned agent."""

    agent_id: str
    items: list[AgentToolBindingItem]


class ToolBindingUpdate(BaseModel):
    """Single tool enable/disable directive."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=64)
    enabled: bool

    @field_validator("tool_name")
    @classmethod
    def strip_tool_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Tool name cannot be empty")
        return cleaned


class AgentToolsUpdateRequest(BaseModel):
    """Bulk update request for an owned agent's tool bindings."""

    model_config = ConfigDict(extra="forbid")

    bindings: list[ToolBindingUpdate] = Field(default_factory=list, max_length=50)
