"""Schemas for service health reporting."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Response model for the GET /health endpoint."""

    status: Literal["ok"] = Field(description="Overall operational status of the API service.")
    service: str = Field(description="Human-readable service name.")
    version: str = Field(description="Current semantic version of the backend service.")
    environment: str = Field(description="Active runtime environment name.")
    timestamp: datetime = Field(description="UTC timestamp when the health check was evaluated.")
