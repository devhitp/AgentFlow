"""Safe declarative template resolution and conditional edge routing (no eval/exec)."""

from __future__ import annotations

import re
from typing import Any

from app.workflows.schemas import EdgeCondition, WorkflowEdgeCreate
from app.workflows.state import WorkflowState

TEMPLATE_VAR_PATTERN = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
_STEP_REF_PATTERN = re.compile(r"^steps\.([a-zA-Z0-9_-]+)\.output$")
_UNCLOSED_OPEN = re.compile(r"\{\{(?![^{}]*\}\})")


class WorkflowRoutingError(Exception):
    """Raised when conditional routing cannot deterministically select a next node."""

    def __init__(self, message: str, *, code: str = "workflow_routing_error") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class TemplateValidationError(ValueError):
    """Raised when a prompt template contains malformed or unauthorized references."""


def extract_template_references(template: str) -> list[str]:
    """Validate template syntax and return all explicit referenced variable paths."""
    stripped = TEMPLATE_VAR_PATTERN.sub("", template)
    if "{{" in stripped or "}}" in stripped or _UNCLOSED_OPEN.search(template):
        raise TemplateValidationError("Malformed template brace syntax")

    refs: list[str] = []
    for match in TEMPLATE_VAR_PATTERN.finditer(template):
        path = match.group(1).strip()
        if path == "input.message" or _STEP_REF_PATTERN.match(path):
            refs.append(path)
        else:
            raise TemplateValidationError(
                f"Unsupported template reference '{path}'. "
                "Allowed: {{input.message}} or {{steps.<node_key>.output}}."
            )
    return refs


def parse_step_reference(path: str) -> str | None:
    """Return the referenced node_key if path matches steps.<node_key>.output."""
    match = _STEP_REF_PATTERN.match(path.strip())
    return match.group(1) if match else None


def resolve_prompt_template(
    template: str | None,
    state: WorkflowState,
    *,
    max_bytes: int = 32768,
) -> str:
    """Resolve a validated prompt template against JSON-serializable WorkflowState."""
    if template is None or not template.strip():
        default_prompt = state["last_output"] or state["original_input"]
        return default_prompt

    def _replace(match: re.Match[str]) -> str:
        path = match.group(1).strip()
        if path == "input.message":
            return state["original_input"]
        step_key = parse_step_reference(path)
        if step_key is not None:
            if step_key not in state["node_outputs"]:
                raise TemplateValidationError(
                    f"Referenced step output 'steps.{step_key}.output' is not available"
                )
            return state["node_outputs"][step_key]
        raise TemplateValidationError(f"Unsupported template reference '{path}'")

    resolved = TEMPLATE_VAR_PATTERN.sub(_replace, template)
    if len(resolved.encode("utf-8")) > max_bytes:
        raise TemplateValidationError("Resolved node prompt exceeded maximum allowed size")
    return resolved


def resolve_condition_field(field: str, state: WorkflowState) -> str:
    """Read an allowed explicit field value from WorkflowState as a string."""
    cleaned = field.strip()
    if cleaned == "input.message":
        return state["original_input"]
    if cleaned == "last_output":
        return state["last_output"]
    step_key = parse_step_reference(cleaned)
    if step_key is not None:
        return state["node_outputs"].get(step_key, "")
    raise WorkflowRoutingError(
        f"Unsupported condition field '{cleaned}'",
        code="invalid_condition_field",
    )


def evaluate_condition(condition: EdgeCondition, state: WorkflowState) -> bool:
    """Evaluate a safe declarative condition without eval/exec."""
    actual = resolve_condition_field(condition.field, state)
    expected = condition.value or ""

    if condition.operator == "equals":
        return actual.strip().lower() == expected.strip().lower()
    if condition.operator == "not_equals":
        return actual.strip().lower() != expected.strip().lower()
    if condition.operator == "contains":
        return expected.lower() in actual.lower()
    if condition.operator == "not_empty":
        return bool(actual.strip())

    raise WorkflowRoutingError(
        f"Unsupported condition operator '{condition.operator}'",
        code="invalid_condition_operator",
    )


def is_default_edge(edge: WorkflowEdgeCreate) -> bool:
    """Return True if an edge acts as an explicit default/fallback branch."""
    if edge.is_default:
        return True
    return bool(edge.condition is not None and edge.condition.is_default)


def choose_next_node(
    source_key: str,
    outgoing_edges: list[WorkflowEdgeCreate],
    state: WorkflowState,
) -> str:
    """Deterministically select the next target node from validated outgoing edges."""
    if not outgoing_edges:
        raise WorkflowRoutingError(f"No outgoing edges defined from node '{source_key}'")

    if len(outgoing_edges) == 1 and outgoing_edges[0].condition is None:
        return outgoing_edges[0].target

    conditional_edges = sorted(
        (e for e in outgoing_edges if e.condition is not None and not is_default_edge(e)),
        key=lambda e: (e.priority, e.target),
    )
    default_edges = [e for e in outgoing_edges if is_default_edge(e) or e.condition is None]

    for edge in conditional_edges:
        assert edge.condition is not None
        if evaluate_condition(edge.condition, state):
            return edge.target

    if len(default_edges) == 1:
        return default_edges[0].target

    raise WorkflowRoutingError(
        f"No conditional edge matched from node '{source_key}' and no default edge is configured.",
        code="workflow_no_matching_route",
    )


def condition_to_storage_dict(edge: WorkflowEdgeCreate) -> dict[str, Any] | None:
    """Serialize edge condition metadata for database persistence."""
    if edge.condition is None and not edge.is_default:
        return None
    if edge.condition is None:
        return {"is_default": True}
    payload = edge.condition.model_dump(mode="json")
    if edge.is_default:
        payload["is_default"] = True
    return payload
