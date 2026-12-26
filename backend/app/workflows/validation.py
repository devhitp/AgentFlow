"""Dedicated DAG validation service for workflow definitions."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from uuid import UUID

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models.agent import Agent
from app.workflows.routing import (
    TemplateValidationError,
    extract_template_references,
    is_default_edge,
    parse_step_reference,
)
from app.workflows.schemas import WorkflowEdgeCreate, WorkflowNodeCreate


@dataclass(frozen=True, slots=True)
class WorkflowValidationLimits:
    """Server-enforced bounds on workflow DAG size."""

    max_nodes: int = 20
    max_edges: int = 40


def _validation_error(message: str, code: str = "invalid_workflow") -> AppError:
    return AppError(
        message,
        code=code,
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )


def _compute_ancestors(
    node_keys: list[str],
    reverse_adj: dict[str, list[str]],
) -> dict[str, set[str]]:
    """Compute all strict ancestor node keys for each node in a DAG."""
    ancestors: dict[str, set[str]] = {}
    for key in node_keys:
        seen: set[str] = set()
        queue = deque(reverse_adj.get(key, ()))
        while queue:
            parent = queue.popleft()
            if parent in seen:
                continue
            seen.add(parent)
            queue.extend(reverse_adj.get(parent, ()))
        ancestors[key] = seen
    return ancestors


class WorkflowValidationService:
    """Validates workflow DAG structure, templates, conditions, and agent ownership."""

    def __init__(self, limits: WorkflowValidationLimits | None = None) -> None:
        self._limits = limits or WorkflowValidationLimits()

    def validate_graph(
        self,
        *,
        nodes: list[WorkflowNodeCreate],
        edges: list[WorkflowEdgeCreate],
    ) -> dict[str, WorkflowNodeCreate]:
        """Validate all static DAG, routing, and template invariants."""
        if len(nodes) > self._limits.max_nodes:
            raise _validation_error(
                f"Workflow exceeds maximum allowed nodes ({self._limits.max_nodes})",
                code="workflow_node_limit_exceeded",
            )
        if len(edges) > self._limits.max_edges:
            raise _validation_error(
                f"Workflow exceeds maximum allowed edges ({self._limits.max_edges})",
                code="workflow_edge_limit_exceeded",
            )

        # Unique node keys and type-specific field checks.
        node_map: dict[str, WorkflowNodeCreate] = {}
        start_nodes: list[str] = []
        end_nodes: list[str] = []

        for node in nodes:
            if node.key in node_map:
                raise _validation_error(f"Duplicate node key '{node.key}'")
            node_map[node.key] = node

            if node.type == "start":
                start_nodes.append(node.key)
                if node.agent_id is not None or node.config is not None:
                    raise _validation_error("Start node cannot define agent_id or config")
            elif node.type == "end":
                end_nodes.append(node.key)
                if node.agent_id is not None or node.config is not None:
                    raise _validation_error("End node cannot define agent_id or config")
            elif node.type == "agent":
                if node.agent_id is None:
                    raise _validation_error(f"Agent node '{node.key}' requires an agent_id")
                if node.config is not None and any(
                    v is not None
                    for v in (
                        node.config.display_name,
                        node.config.description,
                        node.config.instructions,
                        node.config.context_template,
                    )
                ):
                    raise _validation_error(
                        f"Agent node '{node.key}' cannot define approval configuration fields"
                    )
                if node.config is not None and any(
                    v is not None
                    for v in (
                        node.config.delegate_agent_ids,
                        node.config.max_delegations,
                        node.config.delegation_strategy,
                    )
                ):
                    raise _validation_error(
                        f"Agent node '{node.key}' cannot define supervisor configuration fields"
                    )
                if (
                    node.config is not None
                    and node.config.timeout_seconds is not None
                    and node.config.timeout_seconds > 300
                ):
                    raise _validation_error(
                        f"Agent node '{node.key}' timeout_seconds cannot exceed 300"
                    )
            elif node.type == "supervisor":
                if node.agent_id is None:
                    raise _validation_error(f"Supervisor node '{node.key}' requires an agent_id")
                if not node.config or not node.config.delegate_agent_ids:
                    raise _validation_error(
                        f"Supervisor node '{node.key}' requires at least one delegate_agent_id"
                    )
                if node.config.timeout_seconds is not None and node.config.timeout_seconds > 300:
                    raise _validation_error(
                        f"Supervisor node '{node.key}' timeout_seconds cannot exceed 300"
                    )
            elif node.type == "approval":
                if node.agent_id is not None:
                    raise _validation_error(f"Approval node '{node.key}' cannot define an agent_id")
                if node.config is not None and node.config.prompt_template is not None:
                    raise _validation_error(
                        f"Approval node '{node.key}' cannot define prompt_template"
                    )
                if node.config is not None and any(
                    v is not None
                    for v in (
                        node.config.delegate_agent_ids,
                        node.config.max_delegations,
                        node.config.delegation_strategy,
                        node.config.allowed_tools,
                        node.config.max_retries,
                    )
                ):
                    raise _validation_error(
                        f"Approval node '{node.key}' cannot define agent or supervisor fields"
                    )
                if (
                    node.config is not None
                    and node.config.timeout_seconds is not None
                    and node.config.timeout_seconds < 10
                ):
                    raise _validation_error(
                        f"Approval node '{node.key}' timeout_seconds must be at least 10"
                    )

        if len(start_nodes) != 1:
            raise _validation_error("Workflow must contain exactly one 'start' node")
        if len(end_nodes) < 1:
            raise _validation_error("Workflow must contain at least one 'end' node")

        start_key = start_nodes[0]
        end_set = set(end_nodes)

        # Edge reference, self-loop, and duplicate checks.
        forward_adj: dict[str, list[str]] = {key: [] for key in node_map}
        reverse_adj: dict[str, list[str]] = {key: [] for key in node_map}
        outgoing_edges: dict[str, list[WorkflowEdgeCreate]] = {key: [] for key in node_map}
        seen_pairs: set[tuple[str, str]] = set()

        for edge in edges:
            if edge.source not in node_map:
                raise _validation_error(f"Edge references unknown source node '{edge.source}'")
            if edge.target not in node_map:
                raise _validation_error(f"Edge references unknown target node '{edge.target}'")
            if edge.source == edge.target:
                raise _validation_error(f"Self-loop is not allowed on node '{edge.source}'")
            pair = (edge.source, edge.target)
            if pair in seen_pairs:
                raise _validation_error(f"Duplicate edge from '{edge.source}' to '{edge.target}'")
            seen_pairs.add(pair)

            forward_adj[edge.source].append(edge.target)
            reverse_adj[edge.target].append(edge.source)
            outgoing_edges[edge.source].append(edge)

        if reverse_adj[start_key]:
            raise _validation_error("Start node cannot have incoming edges")
        if not forward_adj[start_key]:
            raise _validation_error("Start node must have at least one outgoing edge")
        for end_key in end_set:
            if forward_adj[end_key]:
                raise _validation_error(f"End node '{end_key}' cannot have outgoing edges")
            if not reverse_adj[end_key]:
                raise _validation_error(
                    f"End node '{end_key}' must have at least one incoming edge"
                )

        # Cycle detection via Kahn's topological sort.
        in_degree = {key: len(reverse_adj[key]) for key in node_map}
        queue = deque(key for key, deg in in_degree.items() if deg == 0)
        visited_count = 0
        while queue:
            current = queue.popleft()
            visited_count += 1
            for nxt in forward_adj[current]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)
        if visited_count != len(node_map):
            raise _validation_error("Workflow contains a cycle; only DAGs are supported")

        # Forward reachability from start.
        reachable: set[str] = set()
        queue = deque([start_key])
        while queue:
            current = queue.popleft()
            if current in reachable:
                continue
            reachable.add(current)
            queue.extend(forward_adj[current])
        unreachable = sorted(set(node_map) - reachable)
        if unreachable:
            raise _validation_error(
                f"Disconnected or unreachable nodes from start: {', '.join(unreachable)}"
            )

        # Backward reachability to at least one end node.
        can_reach_end: set[str] = set()
        queue = deque(end_set)
        while queue:
            current = queue.popleft()
            if current in can_reach_end:
                continue
            can_reach_end.add(current)
            queue.extend(reverse_adj[current])
        dead_ends = sorted(set(node_map) - can_reach_end)
        if dead_ends:
            raise _validation_error(f"Nodes without a valid path to end: {', '.join(dead_ends)}")

        # Compute strict ancestors for template and condition validation.
        ancestors = _compute_ancestors(list(node_map.keys()), reverse_adj)

        # Validate conditional routing unambiguity vs explicit parallel fan-out.
        for source_key, out_list in outgoing_edges.items():
            if len(out_list) <= 1:
                if out_list and out_list[0].condition is not None:
                    self._validate_condition_field(
                        out_list[0].condition.field, source_key, node_map, ancestors
                    )
                continue

            # Multiple plain unconditional edges (no conditions, no explicit is_default)
            # represent a parallel fan-out branch in LangGraph.
            is_parallel_fanout = all(
                e.condition is None and not is_default_edge(e) for e in out_list
            )
            if is_parallel_fanout:
                continue

            defaults = [e for e in out_list if is_default_edge(e) or e.condition is None]
            if len(defaults) > 1:
                raise _validation_error(
                    f"Ambiguous routing on node '{source_key}': "
                    "multiple default or unconditional outgoing edges."
                )

            conditionals = [
                e for e in out_list if e.condition is not None and not is_default_edge(e)
            ]
            seen_priorities: set[int] = set()
            for edge in conditionals:
                assert edge.condition is not None
                if edge.condition.operator != "not_empty" and (
                    edge.condition.value is None or edge.condition.value == ""
                ):
                    raise _validation_error(
                        f"Conditional edge '{source_key}->{edge.target}' with operator "
                        f"'{edge.condition.operator}' requires a value."
                    )
                if edge.priority in seen_priorities:
                    raise _validation_error(
                        f"Ambiguous routing on node '{source_key}': "
                        f"duplicate priority {edge.priority} on conditional edges."
                    )
                seen_priorities.add(edge.priority)
                self._validate_condition_field(
                    edge.condition.field, source_key, node_map, ancestors
                )

        # Validate prompt templates on agent/supervisor nodes and context templates on approval.
        for node in nodes:
            if (
                node.type in ("agent", "supervisor")
                and node.config is not None
                and node.config.prompt_template
            ):
                self._validate_template(
                    template=node.config.prompt_template,
                    node_key=node.key,
                    node_map=node_map,
                    ancestors=ancestors,
                    label="prompt template",
                )
            elif (
                node.type == "approval" and node.config is not None and node.config.context_template
            ):
                self._validate_template(
                    template=node.config.context_template,
                    node_key=node.key,
                    node_map=node_map,
                    ancestors=ancestors,
                    label="context template",
                )

        return node_map

    def _validate_template(
        self,
        *,
        template: str,
        node_key: str,
        node_map: dict[str, WorkflowNodeCreate],
        ancestors: dict[str, set[str]],
        label: str,
    ) -> None:
        try:
            refs = extract_template_references(template)
        except TemplateValidationError as exc:
            raise _validation_error(
                f"Invalid {label} on node '{node_key}': {exc}",
                code="invalid_prompt_template",
            ) from exc

        for ref in refs:
            step_key = parse_step_reference(ref)
            if step_key is None:
                continue
            if step_key not in node_map or node_map[step_key].type not in (
                "agent",
                "approval",
                "supervisor",
            ):
                raise _validation_error(
                    f"Template on node '{node_key}' references unknown node '{step_key}'",
                    code="unknown_template_reference",
                )
            if step_key not in ancestors[node_key]:
                raise _validation_error(
                    f"Template on node '{node_key}' references future or non-ancestor "
                    f"node '{step_key}'",
                    code="invalid_template_reference",
                )

    def _validate_condition_field(
        self,
        field: str,
        source_key: str,
        node_map: dict[str, WorkflowNodeCreate],
        ancestors: dict[str, set[str]],
    ) -> None:
        cleaned = field.strip()
        if cleaned in ("input.message", "last_output"):
            return
        step_key = parse_step_reference(cleaned)
        if step_key is None:
            raise _validation_error(
                f"Invalid condition field '{cleaned}' on edge from '{source_key}'. "
                "Allowed: input.message, last_output, or steps.<node_key>.output."
            )
        if step_key not in node_map or node_map[step_key].type not in (
            "agent",
            "approval",
            "supervisor",
        ):
            raise _validation_error(
                f"Condition on '{source_key}' references unknown node '{step_key}'"
            )
        if step_key != source_key and step_key not in ancestors[source_key]:
            raise _validation_error(
                f"Condition on '{source_key}' references non-upstream node '{step_key}'"
            )

    async def validate_agent_ownership(
        self,
        *,
        session: AsyncSession,
        owner_id: UUID,
        nodes: list[WorkflowNodeCreate],
    ) -> dict[UUID, Agent]:
        """Verify every agent/supervisor/delegate reference is an active owned agent."""
        agent_ids: set[UUID] = set()
        for node in nodes:
            if node.type in ("agent", "supervisor") and node.agent_id:
                agent_ids.add(node.agent_id)
            if node.type == "supervisor" and node.config and node.config.delegate_agent_ids:
                agent_ids.update(node.config.delegate_agent_ids)
        if not agent_ids:
            return {}

        stmt = select(Agent).where(Agent.id.in_(agent_ids), Agent.owner_id == owner_id)
        found = {agent.id: agent for agent in (await session.execute(stmt)).scalars().all()}

        missing = agent_ids - set(found.keys())
        if missing:
            raise AppError(
                "One or more workflow nodes reference an agent that does not exist "
                "or is not owned by you.",
                code="invalid_workflow_agent",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        inactive = [agent.name for agent in found.values() if not agent.is_active]
        if inactive:
            raise AppError(
                f"Workflow cannot reference inactive agents: {', '.join(sorted(inactive))}",
                code="workflow_agent_inactive",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        return found
