"""Top-level API router registration."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import (
    agents,
    approvals,
    auth,
    evaluations,
    executions,
    health,
    knowledge,
    memory,
    operations,
    organizations,
    providers,
    tools,
    workflows,
)

api_router = APIRouter()
api_router.include_router(health.router)

v1_router = APIRouter(prefix="/api/v1")
v1_router.include_router(health.router)
v1_router.include_router(auth.router)
v1_router.include_router(agents.router)
v1_router.include_router(providers.router)
v1_router.include_router(tools.router)
v1_router.include_router(knowledge.router)
v1_router.include_router(memory.router)
v1_router.include_router(executions.router)
v1_router.include_router(workflows.router)
v1_router.include_router(approvals.router)
v1_router.include_router(evaluations.router)
v1_router.include_router(organizations.router)
v1_router.include_router(operations.router)
api_router.include_router(v1_router)
