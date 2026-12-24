"""Operational monitoring, queue/worker telemetry, metrics, and execution events API."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from app.api.deps import (
    AppSettingsDep,
    CurrentAdminUser,
    CurrentUser,
    OperationsServiceDep,
    WorkflowExecutionServiceDep,
    is_admin_user,
)
from app.core.errors import AppError

router = APIRouter(tags=["operations"])


class ExecutionEventResponse(BaseModel):
    id: UUID
    execution_id: UUID
    workflow_id: UUID
    job_id: UUID | None = None
    event_type: str
    correlation_id: str | None = None
    metadata_json: dict[str, Any] | None = None
    created_at: datetime


class ExecutionEventListResponse(BaseModel):
    items: list[ExecutionEventResponse]
    total: int
    limit: int
    offset: int


def _serialize_event(ev: Any) -> ExecutionEventResponse:
    return ExecutionEventResponse(
        id=ev.id,
        execution_id=ev.execution_id,
        workflow_id=ev.workflow_id,
        job_id=ev.job_id,
        event_type=ev.event_type,
        correlation_id=ev.correlation_id,
        metadata_json=ev.metadata_json,
        created_at=ev.created_at,
    )


@router.get(
    "/workflow-executions/{execution_id}/events",
    response_model=ExecutionEventListResponse,
    summary="List ordered lifecycle events for an owned workflow execution",
)
async def list_execution_events(
    execution_id: UUID,
    current_user: CurrentUser,
    execution_service: WorkflowExecutionServiceDep,
    ops_service: OperationsServiceDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExecutionEventListResponse:
    # Enforce strict ownership (uniform 404 for cross-user access).
    await execution_service.get_execution(owner_id=current_user.id, execution_id=execution_id)
    rows, total = await ops_service.list_events(
        owner_id=current_user.id,
        execution_id=execution_id,
        limit=limit,
        offset=offset,
    )
    return ExecutionEventListResponse(
        items=[_serialize_event(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/operations/overview",
    summary="Owner-scoped operational overview (includes global worker/queue data for admins)",
)
async def get_operations_overview(
    current_user: CurrentUser,
    ops_service: OperationsServiceDep,
    settings: AppSettingsDep,
) -> dict[str, Any]:
    admin = is_admin_user(current_user, settings)
    my_analytics = await ops_service.get_execution_analytics(owner_id=current_user.id)
    my_queue = await ops_service.get_queue_summary(owner_id=current_user.id)
    my_failures = await ops_service.list_recent_failures(owner_id=current_user.id, limit=10)
    my_events, _ = await ops_service.list_events(owner_id=current_user.id, limit=15, offset=0)

    payload: dict[str, Any] = {
        "scope": "admin" if admin else "owner",
        "is_admin": admin,
        "executions": my_analytics,
        "queue": my_queue,
        "recent_failures": my_failures,
        "recent_events": [_serialize_event(ev).model_dump(mode="json") for ev in my_events],
    }
    if admin:
        payload["global_queue"] = await ops_service.get_queue_summary()
        payload["workers"] = await ops_service.list_workers()
    return payload


@router.get(
    "/operations/queue",
    summary="Global durable queue status (admin only)",
)
async def get_global_queue(
    _admin: CurrentAdminUser,
    ops_service: OperationsServiceDep,
) -> dict[str, Any]:
    return await ops_service.get_queue_summary()


@router.get(
    "/operations/workers",
    summary="Registered background workers and heartbeat status (admin only)",
)
async def get_global_workers(
    _admin: CurrentAdminUser,
    ops_service: OperationsServiceDep,
) -> dict[str, Any]:
    workers = await ops_service.list_workers()
    return {"items": workers, "total": len(workers)}


@router.get(
    "/operations/events",
    response_model=ExecutionEventListResponse,
    summary="Paginated lifecycle events (owner-scoped; global requires admin)",
)
async def list_operations_events(
    current_user: CurrentUser,
    ops_service: OperationsServiceDep,
    settings: AppSettingsDep,
    scope: Literal["owner", "global"] = "owner",
    event_type: Annotated[str | None, Query(max_length=48)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExecutionEventListResponse:
    if scope == "global":
        if not is_admin_user(current_user, settings):
            raise AppError(
                "Administrator privileges are required for global events.",
                code="admin_required",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        owner_filter = None
    else:
        owner_filter = current_user.id

    rows, total = await ops_service.list_events(
        owner_id=owner_filter,
        event_type=event_type,
        limit=limit,
        offset=offset,
    )
    return ExecutionEventListResponse(
        items=[_serialize_event(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/operations/metrics",
    summary="Bounded-cardinality operational metrics JSON or Prometheus text (admin only)",
)
async def get_operations_metrics(
    _admin: CurrentAdminUser,
    ops_service: OperationsServiceDep,
    format: Literal["json", "prometheus"] = "json",
) -> Any:
    if format == "prometheus":
        return PlainTextResponse(
            content=ops_service._metrics.render_prometheus(),  # noqa: SLF001
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )
    return await ops_service.build_metrics_snapshot()
