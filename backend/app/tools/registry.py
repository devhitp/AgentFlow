"""Centralized explicit tool registry (no dynamic module imports)."""

from __future__ import annotations

from app.tools.base import Tool, build_tool_definition
from app.tools.builtin import CalculatorTool, CurrentDatetimeTool
from app.tools.schemas import ToolDefinition


class DuplicateToolError(ValueError):
    """Raised when attempting to register a tool with an already-used name."""


class UnknownToolError(KeyError):
    """Raised when looking up a tool name that is not registered."""


class ToolRegistry:
    """Stores explicitly registered tools keyed by stable unique name."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        """Register a tool by its unique name, rejecting duplicates."""
        name = tool.name.strip()
        if not name:
            raise ValueError("Tool name cannot be empty")
        if name in self._tools:
            raise DuplicateToolError(f"Tool '{name}' is already registered")
        self._tools[name] = tool

    def get(self, name: str) -> Tool:
        """Retrieve a registered tool by exact name."""
        tool = self._tools.get(name)
        if tool is None:
            raise UnknownToolError(f"Tool '{name}' is not registered")
        return tool

    def has(self, name: str) -> bool:
        """Return True if a tool name is explicitly registered."""
        return name in self._tools

    def list_definitions(self) -> list[ToolDefinition]:
        """Return normalized definitions for all registered tools in deterministic order."""
        return [build_tool_definition(self._tools[name]) for name in sorted(self._tools)]

    def get_definitions_for(self, tool_names: set[str] | frozenset[str]) -> list[ToolDefinition]:
        """Return definitions only for registered tools present in the allowed set."""
        return [
            build_tool_definition(self._tools[name])
            for name in sorted(self._tools)
            if name in tool_names
        ]


def create_default_registry() -> ToolRegistry:
    """Create the default registry populated with built-in safe read-only tools."""
    registry = ToolRegistry()
    registry.register(CalculatorTool())
    registry.register(CurrentDatetimeTool())
    return registry
