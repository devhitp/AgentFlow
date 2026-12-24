"""Tests for workflow DAG validation, conditional routing DSL, and template safety."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.core.errors import AppError
from app.workflows.routing import (
    TemplateValidationError,
    WorkflowRoutingError,
    choose_next_node,
    evaluate_condition,
    extract_template_references,
    resolve_prompt_template,
)
from app.workflows.schemas import (
    EdgeCondition,
    WorkflowEdgeCreate,
    WorkflowNodeConfig,
    WorkflowNodeCreate,
)
from app.workflows.state import WorkflowState
from app.workflows.validation import WorkflowValidationLimits, WorkflowValidationService


def _state(
    original: str = "hello world",
    outputs: dict[str, str] | None = None,
    last: str = "",
) -> WorkflowState:
    return {
        "workflow_execution_id": "wf-exec-1",
        "original_input": original,
        "node_outputs": outputs or {},
        "completed_nodes": list((outputs or {}).keys()),
        "current_node_key": None,
        "last_output": last,
        "step_results": [],
        "route_decisions": [],
        "error_code": None,
        "error_message": None,
    }


def _agent_node(key: str, prompt: str | None = None) -> WorkflowNodeCreate:
    cfg = WorkflowNodeConfig(prompt_template=prompt) if prompt is not None else None
    return WorkflowNodeCreate(key=key, type="agent", agent_id=uuid4(), config=cfg)


def test_valid_sequential_workflow_passes_validation() -> None:
    validator = WorkflowValidationService()
    nodes = [
        WorkflowNodeCreate(key="start", type="start"),
        _agent_node("research", "Research: {{input.message}}"),
        _agent_node("analysis", "Analyze: {{steps.research.output}}"),
        WorkflowNodeCreate(key="end", type="end"),
    ]
    edges = [
        WorkflowEdgeCreate(source="start", target="research"),
        WorkflowEdgeCreate(source="research", target="analysis"),
        WorkflowEdgeCreate(source="analysis", target="end"),
    ]
    result = validator.validate_graph(nodes=nodes, edges=edges)
    assert set(result.keys()) == {"start", "research", "analysis", "end"}


def test_structural_graph_errors_are_rejected() -> None:
    validator = WorkflowValidationService()
    a1 = _agent_node("a1")
    a2 = _agent_node("a2")
    start = WorkflowNodeCreate(key="start", type="start")
    end = WorkflowNodeCreate(key="end", type="end")

    # Missing start
    with pytest.raises(AppError, match="exactly one 'start'"):
        validator.validate_graph(
            nodes=[a1, end],
            edges=[WorkflowEdgeCreate(source="a1", target="end")],
        )

    # Missing end
    with pytest.raises(AppError, match="at least one 'end'"):
        validator.validate_graph(
            nodes=[start, a1],
            edges=[WorkflowEdgeCreate(source="start", target="a1")],
        )

    # Duplicate node keys
    with pytest.raises(AppError, match="Duplicate node key"):
        validator.validate_graph(
            nodes=[start, _agent_node("dup"), _agent_node("dup"), end],
            edges=[
                WorkflowEdgeCreate(source="start", target="dup"),
                WorkflowEdgeCreate(source="dup", target="end"),
            ],
        )

    # Missing agent_id on agent node
    with pytest.raises(AppError, match="requires an agent_id"):
        validator.validate_graph(
            nodes=[start, WorkflowNodeCreate(key="bad", type="agent"), end],
            edges=[
                WorkflowEdgeCreate(source="start", target="bad"),
                WorkflowEdgeCreate(source="bad", target="end"),
            ],
        )

    # Missing edge target
    with pytest.raises(AppError, match="unknown target node"):
        validator.validate_graph(
            nodes=[start, a1, end],
            edges=[WorkflowEdgeCreate(source="start", target="ghost")],
        )

    # Self-loop
    with pytest.raises(AppError, match="Self-loop"):
        validator.validate_graph(
            nodes=[start, a1, end],
            edges=[
                WorkflowEdgeCreate(source="start", target="a1"),
                WorkflowEdgeCreate(source="a1", target="a1"),
                WorkflowEdgeCreate(source="a1", target="end"),
            ],
        )

    # Cycle
    with pytest.raises(AppError, match="cycle"):
        validator.validate_graph(
            nodes=[start, a1, a2, end],
            edges=[
                WorkflowEdgeCreate(source="start", target="a1"),
                WorkflowEdgeCreate(source="a1", target="a2"),
                WorkflowEdgeCreate(source="a2", target="a1"),
                WorkflowEdgeCreate(source="a2", target="end"),
            ],
        )

    # Unreachable / disconnected node
    with pytest.raises(AppError, match="unreachable"):
        validator.validate_graph(
            nodes=[start, a1, a2, end],
            edges=[
                WorkflowEdgeCreate(source="start", target="a1"),
                WorkflowEdgeCreate(source="a1", target="end"),
            ],
        )


def test_limits_routing_ambiguity_and_template_validation() -> None:
    small = WorkflowValidationService(WorkflowValidationLimits(max_nodes=3, max_edges=2))
    start = WorkflowNodeCreate(key="start", type="start")
    end = WorkflowNodeCreate(key="end", type="end")
    a1 = _agent_node("a1")
    a2 = _agent_node("a2")

    with pytest.raises(AppError, match="maximum allowed nodes"):
        small.validate_graph(
            nodes=[start, a1, a2, end],
            edges=[
                WorkflowEdgeCreate(source="start", target="a1"),
                WorkflowEdgeCreate(source="a1", target="end"),
            ],
        )

    with pytest.raises(AppError, match="maximum allowed edges"):
        small.validate_graph(
            nodes=[start, a1, end],
            edges=[
                WorkflowEdgeCreate(source="start", target="a1"),
                WorkflowEdgeCreate(source="a1", target="end"),
                WorkflowEdgeCreate(source="start", target="end"),
            ],
        )

    validator = WorkflowValidationService()

    # Ambiguous multiple default/unconditional edges
    with pytest.raises(AppError, match="Ambiguous routing"):
        validator.validate_graph(
            nodes=[start, a1, a2, end],
            edges=[
                WorkflowEdgeCreate(source="start", target="a1"),
                WorkflowEdgeCreate(source="a1", target="a2", is_default=True),
                WorkflowEdgeCreate(source="a1", target="end", is_default=True),
                WorkflowEdgeCreate(source="a2", target="end"),
            ],
        )

    # Duplicate priority on conditional edges
    with pytest.raises(AppError, match="duplicate priority"):
        validator.validate_graph(
            nodes=[start, a1, a2, end],
            edges=[
                WorkflowEdgeCreate(source="start", target="a1"),
                WorkflowEdgeCreate(
                    source="a1",
                    target="a2",
                    priority=1,
                    condition=EdgeCondition(field="last_output", operator="contains", value="a"),
                ),
                WorkflowEdgeCreate(
                    source="a1",
                    target="end",
                    priority=1,
                    condition=EdgeCondition(field="last_output", operator="contains", value="b"),
                ),
                WorkflowEdgeCreate(source="a2", target="end"),
            ],
        )

    # Future template reference rejected
    with pytest.raises(AppError, match="future or non-ancestor"):
        validator.validate_graph(
            nodes=[start, _agent_node("a1", "{{steps.a2.output}}"), a2, end],
            edges=[
                WorkflowEdgeCreate(source="start", target="a1"),
                WorkflowEdgeCreate(source="a1", target="a2"),
                WorkflowEdgeCreate(source="a2", target="end"),
            ],
        )

    # Unknown template reference rejected
    with pytest.raises(AppError, match="unknown node"):
        validator.validate_graph(
            nodes=[start, _agent_node("a1", "{{steps.missing.output}}"), end],
            edges=[
                WorkflowEdgeCreate(source="start", target="a1"),
                WorkflowEdgeCreate(source="a1", target="end"),
            ],
        )

    # Arbitrary expression / malformed braces rejected
    with pytest.raises(TemplateValidationError):
        extract_template_references("{{__import__('os').system('id')}}")
    with pytest.raises(TemplateValidationError):
        extract_template_references("{{input.message")


def test_template_resolver_and_conditional_routing_dsl() -> None:
    st = _state(
        original="topic: AI",
        outputs={"research": "Found enough facts: APPROVED"},
        last="Found enough facts: APPROVED",
    )
    assert resolve_prompt_template("Analyze {{steps.research.output}}", st) == (
        "Analyze Found enough facts: APPROVED"
    )
    assert resolve_prompt_template(None, st) == "Found enough facts: APPROVED"

    assert evaluate_condition(
        EdgeCondition(field="steps.research.output", operator="contains", value="approved"),
        st,
    )
    assert evaluate_condition(
        EdgeCondition(field="input.message", operator="equals", value="topic: ai"),
        st,
    )
    assert evaluate_condition(
        EdgeCondition(field="last_output", operator="not_equals", value="nope"),
        st,
    )
    assert evaluate_condition(
        EdgeCondition(field="last_output", operator="not_empty"),
        st,
    )

    edges = [
        WorkflowEdgeCreate(
            source="research",
            target="writer",
            priority=0,
            condition=EdgeCondition(field="last_output", operator="contains", value="approved"),
        ),
        WorkflowEdgeCreate(
            source="research",
            target="analysis",
            priority=1,
            condition=EdgeCondition(field="last_output", operator="contains", value="retry"),
        ),
    ]
    assert choose_next_node("research", edges, st) == "writer"
    assert choose_next_node("research", edges, _state(last="needs retry")) == "analysis"

    # No matching route and no default raises WorkflowRoutingError
    with pytest.raises(WorkflowRoutingError):
        choose_next_node("research", edges, _state(last="completely unrelated"))


def test_approval_node_validation_rules() -> None:
    validator = WorkflowValidationService()
    start = WorkflowNodeCreate(key="start", type="start")
    agent = _agent_node("draft", "{{input.message}}")
    end = WorkflowNodeCreate(key="end", type="end")

    # Valid approval node with ancestor context_template
    gate = WorkflowNodeCreate(
        key="gate",
        type="approval",
        config=WorkflowNodeConfig(
            display_name="Review Draft",
            instructions="Check facts",
            context_template="Draft: {{steps.draft.output}}",
            timeout_seconds=300,
        ),
    )
    res = validator.validate_graph(
        nodes=[start, agent, gate, end],
        edges=[
            WorkflowEdgeCreate(source="start", target="draft"),
            WorkflowEdgeCreate(source="draft", target="gate"),
            WorkflowEdgeCreate(source="gate", target="end"),
        ],
    )
    assert "gate" in res

    # Approval node cannot specify agent_id
    with pytest.raises(AppError, match="cannot define an agent_id"):
        validator.validate_graph(
            nodes=[
                start,
                WorkflowNodeCreate(key="bad_gate", type="approval", agent_id=uuid4()),
                end,
            ],
            edges=[
                WorkflowEdgeCreate(source="start", target="bad_gate"),
                WorkflowEdgeCreate(source="bad_gate", target="end"),
            ],
        )

    # Approval node cannot specify prompt_template
    with pytest.raises(AppError, match="cannot define prompt_template"):
        validator.validate_graph(
            nodes=[
                start,
                WorkflowNodeCreate(
                    key="bad_gate",
                    type="approval",
                    config=WorkflowNodeConfig(prompt_template="hi"),
                ),
                end,
            ],
            edges=[
                WorkflowEdgeCreate(source="start", target="bad_gate"),
                WorkflowEdgeCreate(source="bad_gate", target="end"),
            ],
        )

    # Agent node cannot specify approval-only config fields
    with pytest.raises(AppError, match="cannot define approval configuration fields"):
        validator.validate_graph(
            nodes=[
                start,
                WorkflowNodeCreate(
                    key="bad_agent",
                    type="agent",
                    agent_id=uuid4(),
                    config=WorkflowNodeConfig(instructions="review"),
                ),
                end,
            ],
            edges=[
                WorkflowEdgeCreate(source="start", target="bad_agent"),
                WorkflowEdgeCreate(source="bad_agent", target="end"),
            ],
        )
