"""Service layer for owner-scoped workflow definition CRUD and validation."""

from __future__ import annotations

from uuid import UUID

from fastapi import status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.models.workflow import Workflow
from app.models.workflow_edge import WorkflowEdge
from app.models.workflow_execution import WorkflowExecution
from app.models.workflow_node import WorkflowNode
from app.workflows.routing import condition_to_storage_dict
from app.workflows.schemas import (
    EdgeCondition,
    WorkflowCreate,
    WorkflowEdgeCreate,
    WorkflowNodeConfig,
    WorkflowNodeCreate,
    WorkflowUpdate,
)
from app.workflows.validation import WorkflowValidationService


def _workflow_not_found_error() -> AppError:
    """Return uniform 404 whether workflow is missing or owned by another user."""
    return AppError(
        "Workflow not found",
        code="workflow_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def node_model_to_schema(node: WorkflowNode) -> WorkflowNodeCreate:
    """Convert a persisted WorkflowNode ORM row to a strict schema object."""
    config = WorkflowNodeConfig.model_validate(node.config) if node.config else None
    return WorkflowNodeCreate(
        key=node.node_key,
        type=node.node_type,  # type: ignore[arg-type]
        agent_id=node.agent_id,
        config=config,
    )


def edge_model_to_schema(edge: WorkflowEdge) -> WorkflowEdgeCreate:
    """Convert a persisted WorkflowEdge ORM row to a strict schema object."""
    raw_cond = edge.condition or {}
    is_default = bool(raw_cond.get("is_default", False))
    condition: EdgeCondition | None = None
    if "field" in raw_cond and "operator" in raw_cond:
        condition = EdgeCondition.model_validate(raw_cond)
    return WorkflowEdgeCreate(
        source=edge.source_node_key,
        target=edge.target_node_key,
        condition=condition,
        is_default=is_default,
        priority=edge.priority,
    )


class WorkflowDefinitionService:
    """Encapsulates strictly owner-scoped workflow DAG management."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        validator: WorkflowValidationService,
    ) -> None:
        self._session = session
        self._validator = validator

    async def _load_workflow(self, *, owner_id: UUID, workflow_id: UUID) -> Workflow:
        stmt = (
            select(Workflow)
            .where(Workflow.id == workflow_id, Workflow.owner_id == owner_id)
            .options(selectinload(Workflow.nodes), selectinload(Workflow.edges))
        )
        workflow = (await self._session.execute(stmt)).scalar_one_or_none()
        if workflow is None:
            raise _workflow_not_found_error()
        return workflow

    async def create_workflow(self, *, owner_id: UUID, data: WorkflowCreate) -> Workflow:
        self._validator.validate_graph(nodes=data.nodes, edges=data.edges)
        await self._validator.validate_agent_ownership(
            session=self._session,
            owner_id=owner_id,
            nodes=data.nodes,
        )

        workflow = Workflow(
            owner_id=owner_id,
            name=data.name,
            description=data.description,
            is_active=data.is_active,
        )
        self._session.add(workflow)
        await self._session.flush()

        for node in data.nodes:
            self._session.add(
                WorkflowNode(
                    workflow_id=workflow.id,
                    node_key=node.key,
                    node_type=node.type,
                    agent_id=node.agent_id,
                    config=node.config.model_dump(mode="json") if node.config else None,
                )
            )
        for edge in data.edges:
            self._session.add(
                WorkflowEdge(
                    workflow_id=workflow.id,
                    source_node_key=edge.source,
                    target_node_key=edge.target,
                    condition=condition_to_storage_dict(edge),
                    priority=edge.priority,
                )
            )

        await self._session.commit()
        return await self._load_workflow(owner_id=owner_id, workflow_id=workflow.id)

    async def get_workflow(self, *, owner_id: UUID, workflow_id: UUID) -> Workflow:
        return await self._load_workflow(owner_id=owner_id, workflow_id=workflow_id)

    async def list_workflows(
        self,
        *,
        owner_id: UUID,
        limit: int,
        offset: int,
    ) -> tuple[list[tuple[Workflow, str | None]], int]:
        """List owned workflows paired with their latest execution status."""
        count_stmt = select(func.count()).select_from(Workflow).where(Workflow.owner_id == owner_id)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(Workflow)
            .where(Workflow.owner_id == owner_id)
            .options(selectinload(Workflow.nodes))
            .order_by(desc(Workflow.updated_at), desc(Workflow.id))
            .limit(limit)
            .offset(offset)
        )
        workflows = list((await self._session.execute(stmt)).scalars().all())
        if not workflows:
            return [], total

        # Fetch latest execution status per workflow.
        wf_ids = [wf.id for wf in workflows]
        exec_stmt = (
            select(WorkflowExecution.workflow_id, WorkflowExecution.status)
            .where(
                WorkflowExecution.owner_id == owner_id,
                WorkflowExecution.workflow_id.in_(wf_ids),
            )
            .order_by(desc(WorkflowExecution.created_at), desc(WorkflowExecution.id))
        )
        latest_status: dict[UUID, str] = {}
        for wf_id, exec_status in (await self._session.execute(exec_stmt)).all():
            if wf_id not in latest_status:
                latest_status[wf_id] = exec_status

        return [(wf, latest_status.get(wf.id)) for wf in workflows], total

    async def update_workflow(
        self,
        *,
        owner_id: UUID,
        workflow_id: UUID,
        data: WorkflowUpdate,
    ) -> Workflow:
        workflow = await self._load_workflow(owner_id=owner_id, workflow_id=workflow_id)
        updates = data.model_dump(exclude_unset=True)

        if "name" in updates:
            if updates["name"] is None:
                raise AppError(
                    "Workflow name cannot be null",
                    code="invalid_workflow_update",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            workflow.name = updates["name"]
        if "description" in updates:
            workflow.description = updates["description"]
        if "is_active" in updates:
            if updates["is_active"] is None:
                raise AppError(
                    "is_active cannot be null",
                    code="invalid_workflow_update",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            workflow.is_active = updates["is_active"]

        new_nodes = data.nodes if "nodes" in updates else None
        new_edges = data.edges if "edges" in updates else None
        if new_nodes is not None or new_edges is not None:
            resolved_nodes = (
                new_nodes
                if new_nodes is not None
                else [node_model_to_schema(n) for n in workflow.nodes]
            )
            resolved_edges = (
                new_edges
                if new_edges is not None
                else [edge_model_to_schema(e) for e in workflow.edges]
            )
            self._validator.validate_graph(nodes=resolved_nodes, edges=resolved_edges)
            await self._validator.validate_agent_ownership(
                session=self._session,
                owner_id=owner_id,
                nodes=resolved_nodes,
            )

            # Clear and replace children cleanly inside the same transaction.
            workflow.nodes.clear()
            workflow.edges.clear()
            await self._session.flush()

            for node in resolved_nodes:
                self._session.add(
                    WorkflowNode(
                        workflow_id=workflow.id,
                        node_key=node.key,
                        node_type=node.type,
                        agent_id=node.agent_id,
                        config=node.config.model_dump(mode="json") if node.config else None,
                    )
                )
            for edge in resolved_edges:
                self._session.add(
                    WorkflowEdge(
                        workflow_id=workflow.id,
                        source_node_key=edge.source,
                        target_node_key=edge.target,
                        condition=condition_to_storage_dict(edge),
                        priority=edge.priority,
                    )
                )

        await self._session.commit()
        return await self._load_workflow(owner_id=owner_id, workflow_id=workflow.id)

    async def delete_workflow(self, *, owner_id: UUID, workflow_id: UUID) -> None:
        workflow = await self._load_workflow(owner_id=owner_id, workflow_id=workflow_id)
        await self._session.delete(workflow)
        await self._session.commit()
