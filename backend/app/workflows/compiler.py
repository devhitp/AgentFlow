"""LangGraph StateGraph compiler translating validated workflow DAGs into runnable graphs."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.workflows.executor import WorkflowNodeExecutor
from app.workflows.routing import choose_next_node
from app.workflows.schemas import WorkflowEdgeCreate, WorkflowNodeCreate
from app.workflows.state import WorkflowState


class LangGraphWorkflowCompiler:
    """Compiles a validated workflow DAG definition into a compiled LangGraph StateGraph."""

    def compile(
        self,
        *,
        nodes: list[WorkflowNodeCreate],
        edges: list[WorkflowEdgeCreate],
        node_executor: WorkflowNodeExecutor,
        checkpointer: BaseCheckpointSaver[Any] | None = None,
    ) -> Any:
        """Build and compile a fresh LangGraph StateGraph for a single workflow execution."""
        graph = StateGraph(WorkflowState)

        node_map: dict[str, WorkflowNodeCreate] = {node.key: node for node in nodes}
        start_key = next(node.key for node in nodes if node.type == "start")
        end_keys = {node.key for node in nodes if node.type == "end"}

        outgoing: dict[str, list[WorkflowEdgeCreate]] = defaultdict(list)
        for edge in edges:
            outgoing[edge.source].append(edge)

        def _langgraph_target(key: str) -> str:
            return END if key in end_keys else key

        # Register async node callables for agent and human-approval nodes.
        for node in nodes:
            if node.type == "agent":

                def _make_agent_handler(bound_node: WorkflowNodeCreate):
                    async def _node_fn(state: WorkflowState) -> dict[str, Any]:
                        return await node_executor.run_node(bound_node, state)

                    return _node_fn

                graph.add_node(node.key, _make_agent_handler(node))
            elif node.type == "approval":

                def _make_approval_handler(bound_node: WorkflowNodeCreate):
                    async def _approval_fn(state: WorkflowState) -> dict[str, Any]:
                        return await node_executor.run_approval_node(bound_node, state)

                    return _approval_fn

                graph.add_node(node.key, _make_approval_handler(node))

        # Wire START outgoing edges.
        start_edges = outgoing[start_key]
        if len(start_edges) == 1 and start_edges[0].condition is None:
            graph.add_edge(START, _langgraph_target(start_edges[0].target))
        else:
            path_map = {e.target: _langgraph_target(e.target) for e in start_edges}

            def _route_start(state: WorkflowState) -> str:
                return choose_next_node(start_key, start_edges, state)

            graph.add_conditional_edges(START, _route_start, path_map)

        # Wire every executable node's (agent, approval) outgoing edges.
        for key, node in node_map.items():
            if node.type not in ("agent", "approval"):
                continue
            out_list = outgoing[key]
            if len(out_list) == 1 and out_list[0].condition is None:
                graph.add_edge(key, _langgraph_target(out_list[0].target))
            else:
                path_map = {e.target: _langgraph_target(e.target) for e in out_list}

                def _make_router(bound_key: str, bound_edges: list[WorkflowEdgeCreate]):
                    def _router(state: WorkflowState) -> str:
                        return choose_next_node(bound_key, bound_edges, state)

                    return _router

                graph.add_conditional_edges(key, _make_router(key, out_list), path_map)

        return graph.compile(checkpointer=checkpointer)
