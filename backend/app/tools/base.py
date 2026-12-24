"""Reusable Tool protocol and helper base types."""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel

from app.tools.schemas import ToolDefinition, ToolPermission


class Tool(Protocol):
    """Contract implemented by every registered AgentFlow tool."""

    @property
    def name(self) -> str:
        """Stable unique tool identifier."""
        ...

    @property
    def description(self) -> str:
        """Human- and model-readable description of what the tool does."""
        ...

    @property
    def permission(self) -> ToolPermission:
        """Static safety classification for the tool."""
        ...

    @property
    def timeout_seconds(self) -> float:
        """Maximum execution time in seconds for this tool."""
        ...

    @property
    def args_model(self) -> type[BaseModel]:
        """Strict Pydantic model used to validate tool arguments."""
        ...

    async def execute(self, args: BaseModel) -> dict[str, Any]:
        """Execute the tool with validated arguments and return a JSON-serializable dict."""
        ...


def build_tool_definition(tool: Tool) -> ToolDefinition:
    """Build a normalized ToolDefinition from a registered Tool instance."""
    schema = tool.args_model.model_json_schema()
    schema.pop("title", None)
    return ToolDefinition(
        name=tool.name,
        description=tool.description,
        input_schema=schema,
        permission=tool.permission,
        timeout_seconds=tool.timeout_seconds,
    )
