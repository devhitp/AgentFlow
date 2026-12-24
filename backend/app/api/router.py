"""Top-level API router registration."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import agents, auth, health

api_router = APIRouter()
api_router.include_router(health.router)

v1_router = APIRouter(prefix="/api/v1")
v1_router.include_router(auth.router)
v1_router.include_router(agents.router)
api_router.include_router(v1_router)
