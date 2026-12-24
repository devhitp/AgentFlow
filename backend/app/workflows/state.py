"""JSON-serializable LangGraph state definition for workflow executions."""

from __future__ import annotations

from typing import Any, TypedDict


class WorkflowState(TypedDict):
    """Serializable state carried through a LangGraph StateGraph run.

    Never store ORM instances, DB sessions, HTTP clients, or arbitrary Python objects here.
    """

    workflow_execution_id: str
    original_input: str
    node_outputs: dict[str, str]
    completed_nodes: list[str]
    current_node_key: str | None
    last_output: str
    step_results: list[dict[str, Any]]
    route_decisions: list[dict[str, str]]
    error_code: str | None
    error_message: str | None
