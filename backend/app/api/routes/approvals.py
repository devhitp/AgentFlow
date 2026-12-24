"""Human-in-the-loop workflow approval inbox and decision API routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import ApprovalServiceDep, CurrentUser
from app.models.workflow_execution_approval import ApprovalStatus, WorkflowExecutionApproval
from app.workflows.schemas import (
    ApprovalDecisionRequest,
    ApprovalListResponse,
    ApprovalResponse,
)

router = APIRouter(prefix="/approvals", tags=["approvals"])

DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100


def serialize_approval(
    approval: WorkflowExecutionApproval,
    workflow_name: str | None = None,
) -> ApprovalResponse:
    return ApprovalResponse(
        id=approval.id,
        workflow_execution_id=approval.workflow_execution_id,
        workflow_id=approval.workflow_id,
        workflow_name=workflow_name,
        owner_id=approval.owner_id,
        node_key=approval.node_key,
        display_name=approval.display_name,
        instructions=approval.instructions,
        context_json=approval.context_json,
        status=approval.status,  # type: ignore[arg-type]
        decision=approval.decision,
        decision_comment=approval.decision_comment,
        reviewer_id=approval.reviewer_id,
        decided_at=approval.decided_at,
        expires_at=approval.expires_at,
        created_at=approval.created_at,
        updated_at=approval.updated_at,
    )


@router.get(
    "",
    response_model=ApprovalListResponse,
    status_code=status.HTTP_200_OK,
    summary="List approval requests owned by the authenticated user",
)
async def list_approvals(
    current_user: CurrentUser,
    approval_service: ApprovalServiceDep,
    status_filter: Annotated[ApprovalStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApprovalListResponse:
    rows, total, wf_names = await approval_service.list_approvals(
        owner_id=current_user.id,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )
    return ApprovalListResponse(
        items=[serialize_approval(row, wf_names.get(row.workflow_id)) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{approval_id}",
    response_model=ApprovalResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a single owned approval request",
)
async def get_approval(
    approval_id: UUID,
    current_user: CurrentUser,
    approval_service: ApprovalServiceDep,
) -> ApprovalResponse:
    approval, wf_name = await approval_service.get_approval(
        owner_id=current_user.id,
        approval_id=approval_id,
    )
    return serialize_approval(approval, wf_name)


@router.post(
    "/{approval_id}/approve",
    response_model=ApprovalResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve a pending request and enqueue workflow resumption from checkpoint",
)
async def approve_request(
    approval_id: UUID,
    current_user: CurrentUser,
    approval_service: ApprovalServiceDep,
    payload: ApprovalDecisionRequest | None = None,
) -> ApprovalResponse:
    comment = payload.comment if payload is not None else None
    approval, wf_name = await approval_service.approve(
        owner_id=current_user.id,
        approval_id=approval_id,
        comment=comment,
    )
    return serialize_approval(approval, wf_name)


@router.post(
    "/{approval_id}/reject",
    response_model=ApprovalResponse,
    status_code=status.HTTP_200_OK,
    summary="Reject a pending request and terminate the workflow execution",
)
async def reject_request(
    approval_id: UUID,
    current_user: CurrentUser,
    approval_service: ApprovalServiceDep,
    payload: ApprovalDecisionRequest | None = None,
) -> ApprovalResponse:
    comment = payload.comment if payload is not None else None
    approval, wf_name = await approval_service.reject(
        owner_id=current_user.id,
        approval_id=approval_id,
        comment=comment,
    )
    return serialize_approval(approval, wf_name)
