"""Multi-agent workflow CRUD and LangGraph execution API routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query, Response, status

from app.api.deps import (
    CurrentUser,
    WorkflowDefinitionServiceDep,
    WorkflowExecutionServiceDep,
)
from app.api.routes.approvals import serialize_approval
from app.models.workflow import Workflow
from app.models.workflow_execution import WorkflowExecution
from app.models.workflow_step import WorkflowStep
from app.workflows.schemas import (
    WorkflowCreate,
    WorkflowEdgeResponse,
    WorkflowExecutionListResponse,
    WorkflowExecutionResponse,
    WorkflowListItemResponse,
    WorkflowListResponse,
    WorkflowNodeResponse,
    WorkflowResponse,
    WorkflowRunRequest,
    WorkflowStepResponse,
    WorkflowUpdate,
)

router = APIRouter(tags=["workflows"])

DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100


def _serialize_workflow(workflow: Workflow) -> WorkflowResponse:
    nodes = [
        WorkflowNodeResponse(
            key=n.node_key,
            type=n.node_type,  # type: ignore[arg-type]
            agent_id=n.agent_id,
            config=n.config,
        )
        for n in workflow.nodes
    ]
    edges = [
        WorkflowEdgeResponse(
            source=e.source_node_key,
            target=e.target_node_key,
            condition=e.condition,
            is_default=bool((e.condition or {}).get("is_default", False)),
            priority=e.priority,
        )
        for e in workflow.edges
    ]
    return WorkflowResponse(
        id=workflow.id,
        owner_id=workflow.owner_id,
        name=workflow.name,
        description=workflow.description,
        is_active=workflow.is_active,
        nodes=nodes,
        edges=edges,
        agent_node_count=sum(1 for n in nodes if n.type in ("agent", "supervisor")),
        created_at=workflow.created_at,
        updated_at=workflow.updated_at,
    )


def _serialize_step(step: WorkflowStep, agent_names: dict[UUID, str]) -> WorkflowStepResponse:
    return WorkflowStepResponse(
        id=step.id,
        workflow_execution_id=step.workflow_execution_id,
        node_key=step.node_key,
        agent_id=step.agent_id,
        agent_name=agent_names.get(step.agent_id) if step.agent_id else None,
        agent_execution_id=step.agent_execution_id,
        parent_step_id=step.parent_step_id,
        sequence_number=step.sequence_number,
        status=step.status,
        input_json=step.input_json,
        output_json=step.output_json,
        task_metadata_json=step.task_metadata_json,
        duration_ms=step.duration_ms,
        error_code=step.error_code,
        error_message=step.error_message,
        started_at=step.started_at,
        completed_at=step.completed_at,
    )


def _serialize_execution(
    execution: WorkflowExecution,
    agent_names: dict[UUID, str],
) -> WorkflowExecutionResponse:
    approvals = [serialize_approval(a) for a in getattr(execution, "approvals", [])]
    pending_approval_id = next(
        (a.id for a in approvals if a.status == "pending"),
        None,
    )
    return WorkflowExecutionResponse(
        id=execution.id,
        workflow_id=execution.workflow_id,
        owner_id=execution.owner_id,
        status=execution.status,  # type: ignore[arg-type]
        checkpoint_thread_id=execution.checkpoint_thread_id,
        attempt_count=execution.attempt_count,
        max_attempts=execution.max_attempts,
        input_json=execution.input_json,
        output_json=execution.output_json,
        current_node_key=execution.current_node_key,
        total_nodes=execution.total_nodes,
        completed_nodes=execution.completed_nodes,
        error_code=execution.error_code,
        error_message=execution.error_message,
        duration_ms=execution.duration_ms,
        cancel_requested_at=execution.cancel_requested_at,
        paused_at=execution.paused_at,
        started_at=execution.started_at,
        completed_at=execution.completed_at,
        created_at=execution.created_at,
        updated_at=execution.updated_at,
        pending_approval_id=pending_approval_id,
        steps=[_serialize_step(s, agent_names) for s in execution.steps],
        approvals=approvals,
    )


@router.post(
    "/workflows",
    response_model=WorkflowResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new multi-agent workflow DAG",
)
async def create_workflow(
    payload: WorkflowCreate,
    current_user: CurrentUser,
    definition_service: WorkflowDefinitionServiceDep,
) -> WorkflowResponse:
    workflow = await definition_service.create_workflow(owner_id=current_user.id, data=payload)
    return _serialize_workflow(workflow)


@router.get(
    "/workflows",
    response_model=WorkflowListResponse,
    status_code=status.HTTP_200_OK,
    summary="List workflows owned by the authenticated user",
)
async def list_workflows(
    current_user: CurrentUser,
    definition_service: WorkflowDefinitionServiceDep,
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> WorkflowListResponse:
    rows, total = await definition_service.list_workflows(
        owner_id=current_user.id,
        limit=limit,
        offset=offset,
    )
    items = [
        WorkflowListItemResponse(
            id=wf.id,
            owner_id=wf.owner_id,
            name=wf.name,
            description=wf.description,
            is_active=wf.is_active,
            agent_node_count=sum(1 for n in wf.nodes if n.node_type == "agent"),
            last_execution_status=last_status,  # type: ignore[arg-type]
            created_at=wf.created_at,
            updated_at=wf.updated_at,
        )
        for wf, last_status in rows
    ]
    return WorkflowListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/workflows/{workflow_id}",
    response_model=WorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve an owned workflow definition",
)
async def get_workflow(
    workflow_id: UUID,
    current_user: CurrentUser,
    definition_service: WorkflowDefinitionServiceDep,
) -> WorkflowResponse:
    workflow = await definition_service.get_workflow(
        owner_id=current_user.id,
        workflow_id=workflow_id,
    )
    return _serialize_workflow(workflow)


@router.patch(
    "/workflows/{workflow_id}",
    response_model=WorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Update an owned workflow definition",
)
async def update_workflow(
    workflow_id: UUID,
    payload: WorkflowUpdate,
    current_user: CurrentUser,
    definition_service: WorkflowDefinitionServiceDep,
) -> WorkflowResponse:
    workflow = await definition_service.update_workflow(
        owner_id=current_user.id,
        workflow_id=workflow_id,
        data=payload,
    )
    return _serialize_workflow(workflow)


@router.delete(
    "/workflows/{workflow_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an owned workflow definition",
)
async def delete_workflow(
    workflow_id: UUID,
    current_user: CurrentUser,
    definition_service: WorkflowDefinitionServiceDep,
) -> Response:
    await definition_service.delete_workflow(
        owner_id=current_user.id,
        workflow_id=workflow_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/workflows/{workflow_id}/run",
    response_model=WorkflowExecutionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Enqueue an owned workflow for durable asynchronous LangGraph execution",
)
async def run_workflow(
    workflow_id: UUID,
    payload: WorkflowRunRequest,
    current_user: CurrentUser,
    execution_service: WorkflowExecutionServiceDep,
    idempotency_key_header: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> WorkflowExecutionResponse:
    resolved_key = payload.idempotency_key or (
        idempotency_key_header.strip() if idempotency_key_header else None
    )
    execution, agent_names = await execution_service.enqueue_workflow(
        owner_id=current_user.id,
        workflow_id=workflow_id,
        message=payload.message,
        idempotency_key=resolved_key or None,
    )
    return _serialize_execution(execution, agent_names)


@router.post(
    "/workflow-executions/{execution_id}/cancel",
    response_model=WorkflowExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Request cooperative cancellation of a queued, running, or paused workflow execution",
)
async def cancel_workflow_execution(
    execution_id: UUID,
    current_user: CurrentUser,
    execution_service: WorkflowExecutionServiceDep,
) -> WorkflowExecutionResponse:
    execution, agent_names = await execution_service.cancel_execution(
        owner_id=current_user.id,
        execution_id=execution_id,
    )
    return _serialize_execution(execution, agent_names)


@router.get(
    "/workflows/{workflow_id}/executions",
    response_model=WorkflowExecutionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List execution history for an owned workflow",
)
async def list_workflow_executions(
    workflow_id: UUID,
    current_user: CurrentUser,
    execution_service: WorkflowExecutionServiceDep,
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> WorkflowExecutionListResponse:
    items, total, agent_names = await execution_service.list_executions(
        owner_id=current_user.id,
        workflow_id=workflow_id,
        limit=limit,
        offset=offset,
    )
    return WorkflowExecutionListResponse(
        items=[_serialize_execution(item, agent_names) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/workflow-executions/{execution_id}",
    response_model=WorkflowExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a single workflow execution owned by the authenticated user",
)
async def get_workflow_execution(
    execution_id: UUID,
    current_user: CurrentUser,
    execution_service: WorkflowExecutionServiceDep,
) -> WorkflowExecutionResponse:
    execution, agent_names = await execution_service.get_execution(
        owner_id=current_user.id,
        execution_id=execution_id,
    )
    return _serialize_execution(execution, agent_names)


@router.get(
    "/workflow-executions/{execution_id}/steps",
    response_model=list[WorkflowStepResponse],
    status_code=status.HTTP_200_OK,
    summary="List ordered steps for an owned workflow execution",
)
async def list_workflow_execution_steps(
    execution_id: UUID,
    current_user: CurrentUser,
    execution_service: WorkflowExecutionServiceDep,
) -> list[WorkflowStepResponse]:
    steps, agent_names = await execution_service.list_execution_steps(
        owner_id=current_user.id,
        execution_id=execution_id,
    )
    return [_serialize_step(s, agent_names) for s in steps]
