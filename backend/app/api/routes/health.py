"""Liveness (/health) and dependency readiness (/ready) endpoints."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.providers.base import ModelProvider
from app.schemas.health import DependencyStatus, HealthResponse, ReadinessResponse
from app.services.health import get_health_status
from app.services.operations_service import WorkerHeartbeatService

router = APIRouter(tags=["system"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service liveness check",
    description="Return whether the API process is alive without hitting external dependencies.",
)
async def read_health(request: Request) -> HealthResponse:
    settings: Settings = request.app.state.settings
    return get_health_status(settings)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Service readiness check",
    description="Verify database connectivity, required schema, pgvector, worker, and provider.",
)
async def read_readiness(request: Request) -> JSONResponse:
    settings: Settings = request.app.state.settings
    db_manager: DatabaseManager = request.app.state.db
    providers: dict[str, ModelProvider] = request.app.state.providers

    checks: dict[str, DependencyStatus] = {}
    ready = True

    db_ok, db_latency, db_err = await db_manager.ping()
    if db_ok:
        checks["database"] = DependencyStatus(status="ok", latency_ms=db_latency)
    else:
        checks["database"] = DependencyStatus(status="unavailable", detail=db_err)
        ready = False

    if db_ok:
        schema_ok, missing = await db_manager.check_schema()
        if schema_ok:
            checks["schema"] = DependencyStatus(status="ok")
        else:
            checks["schema"] = DependencyStatus(
                status="unavailable",
                detail=f"missing_tables:{len(missing)}",
            )
            ready = False
    else:
        checks["schema"] = DependencyStatus(status="unavailable", detail="database_unreachable")

    pgvector_state = await db_manager.check_pgvector()
    if pgvector_state == "available":
        checks["pgvector"] = DependencyStatus(status="ok")
    elif pgvector_state == "unsupported_dialect":
        checks["pgvector"] = DependencyStatus(status="not_configured", detail="sqlite_dialect")
        if settings.require_pgvector_for_readiness:
            ready = False
    else:
        checks["pgvector"] = DependencyStatus(status="degraded", detail=pgvector_state)
        if settings.require_pgvector_for_readiness:
            ready = False

    # Worker status is informational (does not mark API unready when scaling workers independently).
    if db_ok and checks["schema"].status == "ok":
        try:
            async with db_manager.session_factory() as hb_session:
                hb_svc = WorkerHeartbeatService(hb_session)
                workers = await hb_svc.list_workers(
                    stale_after_seconds=settings.worker_stale_after_seconds
                )
            active = sum(1 for w in workers if w["status"] in ("idle", "busy", "starting"))
            stale = sum(1 for w in workers if w["is_stale"])
            if active > 0:
                checks["workers"] = DependencyStatus(status="ok", detail=f"active:{active}")
            elif stale > 0:
                checks["workers"] = DependencyStatus(status="degraded", detail=f"stale:{stale}")
            else:
                checks["workers"] = DependencyStatus(status="degraded", detail="no_active_workers")
        except Exception:
            checks["workers"] = DependencyStatus(status="degraded", detail="unavailable")

    # Provider outage is degraded only — never marks the entire API unready.
    ollama = providers.get("ollama")
    if ollama is not None:
        try:
            p_status = await ollama.check_health()
            if p_status.status == "connected":
                checks["ollama"] = DependencyStatus(status="ok", detail=p_status.version)
            else:
                checks["ollama"] = DependencyStatus(status="degraded", detail="disconnected")
        except Exception:
            checks["ollama"] = DependencyStatus(status="degraded", detail="unreachable")

    body = ReadinessResponse(
        status="ready" if ready else "not_ready",
        service=settings.app_name,
        version=settings.app_version,
        timestamp=datetime.now(UTC),
        checks=checks,
    )
    http_status = status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=http_status, content=body.model_dump(mode="json"))
