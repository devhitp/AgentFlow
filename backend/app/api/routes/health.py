"""Health check endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.core.config import Settings
from app.schemas.health import HealthResponse
from app.services.health import get_health_status

router = APIRouter(tags=["system"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service health check",
    description="Return the current operational status and metadata for the AgentFlow API service.",
)
async def read_health(request: Request) -> HealthResponse:
    """Return service status metadata without exposing secrets or internal state."""
    settings: Settings = request.app.state.settings
    return get_health_status(settings)
