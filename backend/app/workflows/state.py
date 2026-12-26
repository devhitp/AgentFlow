"""JSON-serializable LangGraph state definition with parallel-safe reducers."""

from __future__ import annotations

from typing import Annotated, Any, TypedDict


def _merge_dicts(left: dict[str, str], right: dict[str, str]) -> dict[str, str]:
    merged = dict(left or {})
    merged.update(right or {})
    return merged


def _append_unique(left: list[str], right: list[str]) -> list[str]:
    result = list(left or [])
    seen = set(result)
    for item in right or []:
        if item not in seen:
            result.append(item)
            seen.add(item)
    return result


def _append_list(left: list[Any], right: list[Any]) -> list[Any]:
    return [*(left or []), *(right or [])]


def _keep_last(left: Any, right: Any) -> Any:
    return right if right is not None else left


class WorkflowState(TypedDict):
    """Serializable state carried through a LangGraph StateGraph run.

    Reducers allow true parallel fan-out/fan-in branches to merge outputs and
    step records safely without raising LangGraph InvalidUpdateError.

    Never store ORM instances, DB sessions, HTTP clients, or arbitrary Python objects here.
    """

    workflow_execution_id: Annotated[str, _keep_last]
    original_input: Annotated[str, _keep_last]
    node_outputs: Annotated[dict[str, str], _merge_dicts]
    completed_nodes: Annotated[list[str], _append_unique]
    current_node_key: Annotated[str | None, _keep_last]
    last_output: Annotated[str, _keep_last]
    step_results: Annotated[list[dict[str, Any]], _append_list]
    route_decisions: Annotated[list[dict[str, str]], _append_list]
    error_code: Annotated[str | None, _keep_last]
    error_message: Annotated[str | None, _keep_last]
