"""Schemas for service liveness and dependency readiness reporting."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Response model for the GET /health liveness endpoint."""

    status: Literal["ok"] = Field(description="Overall operational status of the API service.")
    service: str = Field(description="Human-readable service name.")
    version: str = Field(description="Current semantic version of the backend service.")
    environment: str = Field(description="Active runtime environment name.")
    timestamp: datetime = Field(description="UTC timestamp when the health check was evaluated.")


class DependencyStatus(BaseModel):
    """Safe, non-sensitive status of an individual runtime dependency."""

    status: Literal["ok", "degraded", "unavailable", "not_configured"]
    latency_ms: int | None = None
    detail: str | None = None


class ReadinessResponse(BaseModel):
    """Response model for the GET /ready dependency readiness endpoint."""

    status: Literal["ready", "not_ready"]
    service: str
    version: str
    timestamp: datetime
    checks: dict[str, DependencyStatus]
