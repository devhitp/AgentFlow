"""Normalized internal types for tools, tool calls, and execution results."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

ToolPermission = Literal["read_only"]
ToolCallStatus = Literal["succeeded", "failed"]


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """Provider-agnostic metadata describing a registered tool."""

    name: str
    description: str
    input_schema: dict[str, Any]
    permission: ToolPermission
    timeout_seconds: float


@dataclass(frozen=True, slots=True)
class ToolCallRequest:
    """Normalized request from a model to invoke a tool."""

    name: str
    arguments: dict[str, Any]
    call_id: str | None = None


@dataclass(frozen=True, slots=True)
class ToolExecutionResult:
    """Sanitized outcome of attempting to execute a tool call."""

    tool_name: str
    status: ToolCallStatus
    arguments_json: str
    output_json: str | None
    error_code: str | None
    error_message: str | None
    duration_ms: int
    model_content: str
