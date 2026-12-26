"""LangGraph StateGraph compiler translating validated workflow DAGs into runnable graphs."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.workflows.executor import WorkflowNodeExecutor
from app.workflows.routing import choose_next_node, is_default_edge
from app.workflows.schemas import WorkflowEdgeCreate, WorkflowNodeCreate
from app.workflows.state import WorkflowState


class LangGraphWorkflowCompiler:
    """Compiles a validated workflow DAG definition into a compiled LangGraph StateGraph.

    Supports sequential chains, conditional routing, human approval interrupts,
    supervisor-worker delegation nodes, and parallel fan-out / fan-in branches.
    """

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

        for node in nodes:
            if node.type == "agent":

                def _make_agent_handler(bound_node: WorkflowNodeCreate):
                    async def _node_fn(state: WorkflowState) -> dict[str, Any]:
                        return await node_executor.run_node(bound_node, state)

                    return _node_fn

                graph.add_node(node.key, _make_agent_handler(node))
            elif node.type == "supervisor":

                def _make_supervisor_handler(bound_node: WorkflowNodeCreate):
                    async def _supervisor_fn(state: WorkflowState) -> dict[str, Any]:
                        return await node_executor.run_supervisor_node(bound_node, state)

                    return _supervisor_fn

                graph.add_node(node.key, _make_supervisor_handler(node))
            elif node.type == "approval":

                def _make_approval_handler(bound_node: WorkflowNodeCreate):
                    async def _approval_fn(state: WorkflowState) -> dict[str, Any]:
                        return await node_executor.run_approval_node(bound_node, state)

                    return _approval_fn

                graph.add_node(node.key, _make_approval_handler(node))

        def _wire_outgoing(src_lg: str, src_key: str, out_list: list[WorkflowEdgeCreate]) -> None:
            if not out_list:
                return
            is_parallel_fanout = len(out_list) > 1 and all(
                e.condition is None and not is_default_edge(e) for e in out_list
            )
            if len(out_list) == 1 and out_list[0].condition is None:
                graph.add_edge(src_lg, _langgraph_target(out_list[0].target))
            elif is_parallel_fanout:
                for edge in out_list:
                    graph.add_edge(src_lg, _langgraph_target(edge.target))
            else:
                path_map = {e.target: _langgraph_target(e.target) for e in out_list}

                def _make_router(bound_key: str, bound_edges: list[WorkflowEdgeCreate]):
                    def _router(state: WorkflowState) -> str:
                        return choose_next_node(bound_key, bound_edges, state)

                    return _router

                graph.add_conditional_edges(src_lg, _make_router(src_key, out_list), path_map)

        _wire_outgoing(START, start_key, outgoing[start_key])

        for key, node in node_map.items():
            if node.type not in ("agent", "approval", "supervisor"):
                continue
            _wire_outgoing(key, key, outgoing[key])

        return graph.compile(checkpointer=checkpointer)
