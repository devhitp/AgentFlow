"""Enterprise organization, RBAC membership, quota usage, and audit log API routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.api.deps import CurrentUser, DbSession
from app.models.organization import OrgRole
from app.services.organization_service import ROLE_PERMISSIONS, OrganizationService

router = APIRouter(prefix="/organizations", tags=["organizations"])


class OrganizationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=1, max_length=80)
    max_agents: int = Field(default=50, ge=1, le=10000)
    max_workflows: int = Field(default=50, ge=1, le=10000)
    max_daily_executions: int = Field(default=500, ge=1, le=1_000_000)
    allowed_providers: list[str] | None = Field(default=None, max_length=16)


class OrganizationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    max_agents: int | None = Field(default=None, ge=1, le=10000)
    max_workflows: int | None = Field(default=None, ge=1, le=10000)
    max_daily_executions: int | None = Field(default=None, ge=1, le=1_000_000)
    allowed_providers: list[str] | None = Field(default=None, max_length=16)


class OrganizationResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    role: str
    permissions: list[str]
    max_agents: int
    max_workflows: int
    max_daily_executions: int
    allowed_providers: list[str] | None = None
    created_at: datetime
    updated_at: datetime


class MemberAddRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    role: OrgRole = "viewer"


class MemberRoleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: OrgRole


class MemberResponse(BaseModel):
    id: UUID
    organization_id: UUID
    user_id: UUID
    email: str
    role: str
    created_at: datetime
    updated_at: datetime


class AuditLogResponse(BaseModel):
    id: UUID
    organization_id: UUID | None
    actor_id: UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    metadata_json: dict[str, Any] | None
    correlation_id: str | None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    items: list[AuditLogResponse]
    total: int
    limit: int
    offset: int


def _serialize_org(org: Any, role: str) -> OrganizationResponse:
    return OrganizationResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        role=role,
        permissions=sorted(ROLE_PERMISSIONS.get(role, frozenset())),
        max_agents=org.max_agents,
        max_workflows=org.max_workflows,
        max_daily_executions=org.max_daily_executions,
        allowed_providers=org.allowed_providers_json,
        created_at=org.created_at,
        updated_at=org.updated_at,
    )


@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
async def create_organization(
    payload: OrganizationCreate,
    current_user: CurrentUser,
    session: DbSession,
) -> OrganizationResponse:
    svc = OrganizationService(session)
    org, role = await svc.create_organization(
        creator_id=current_user.id,
        name=payload.name,
        slug=payload.slug,
        max_agents=payload.max_agents,
        max_workflows=payload.max_workflows,
        max_daily_executions=payload.max_daily_executions,
        allowed_providers=payload.allowed_providers,
    )
    return _serialize_org(org, role)


@router.get("", response_model=list[OrganizationResponse])
async def list_organizations(
    current_user: CurrentUser,
    session: DbSession,
) -> list[OrganizationResponse]:
    svc = OrganizationService(session)
    rows = await svc.list_organizations(user_id=current_user.id)
    return [_serialize_org(org, role) for org, role in rows]


@router.get("/{org_id}", response_model=OrganizationResponse)
async def get_organization(
    org_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> OrganizationResponse:
    svc = OrganizationService(session)
    org, role = await svc.get_organization(org_id=org_id, user_id=current_user.id)
    return _serialize_org(org, role)


@router.patch("/{org_id}", response_model=OrganizationResponse)
async def update_organization(
    org_id: UUID,
    payload: OrganizationUpdate,
    current_user: CurrentUser,
    session: DbSession,
) -> OrganizationResponse:
    svc = OrganizationService(session)
    org, role = await svc.update_organization(
        org_id=org_id,
        user_id=current_user.id,
        updates=payload.model_dump(exclude_unset=True),
    )
    return _serialize_org(org, role)


@router.delete("/{org_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_organization(
    org_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> Response:
    svc = OrganizationService(session)
    await svc.delete_organization(org_id=org_id, user_id=current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{org_id}/members", response_model=list[MemberResponse])
async def list_members(
    org_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> list[MemberResponse]:
    svc = OrganizationService(session)
    rows = await svc.list_members(org_id=org_id, user_id=current_user.id)
    return [
        MemberResponse(
            id=m.id,
            organization_id=m.organization_id,
            user_id=m.user_id,
            email=email,
            role=m.role,
            created_at=m.created_at,
            updated_at=m.updated_at,
        )
        for m, email in rows
    ]


@router.post(
    "/{org_id}/members", response_model=MemberResponse, status_code=status.HTTP_201_CREATED
)
async def add_member(
    org_id: UUID,
    payload: MemberAddRequest,
    current_user: CurrentUser,
    session: DbSession,
) -> MemberResponse:
    svc = OrganizationService(session)
    m, email = await svc.add_member(
        org_id=org_id,
        actor_id=current_user.id,
        email=str(payload.email),
        role=payload.role,
    )
    return MemberResponse(
        id=m.id,
        organization_id=m.organization_id,
        user_id=m.user_id,
        email=email,
        role=m.role,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


@router.patch("/{org_id}/members/{member_id}", response_model=MemberResponse)
async def update_member_role(
    org_id: UUID,
    member_id: UUID,
    payload: MemberRoleUpdateRequest,
    current_user: CurrentUser,
    session: DbSession,
) -> MemberResponse:
    svc = OrganizationService(session)
    m, email = await svc.update_member_role(
        org_id=org_id,
        actor_id=current_user.id,
        member_id=member_id,
        new_role=payload.role,
    )
    return MemberResponse(
        id=m.id,
        organization_id=m.organization_id,
        user_id=m.user_id,
        email=email,
        role=m.role,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


@router.delete("/{org_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    org_id: UUID,
    member_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> Response:
    svc = OrganizationService(session)
    await svc.remove_member(org_id=org_id, actor_id=current_user.id, member_id=member_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{org_id}/audit-logs", response_model=AuditLogListResponse)
async def list_audit_logs(
    org_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AuditLogListResponse:
    svc = OrganizationService(session)
    rows, total = await svc.list_audit_logs(
        org_id=org_id, user_id=current_user.id, limit=limit, offset=offset
    )
    return AuditLogListResponse(
        items=[
            AuditLogResponse(
                id=r.id,
                organization_id=r.organization_id,
                actor_id=r.actor_id,
                action=r.action,
                resource_type=r.resource_type,
                resource_id=r.resource_id,
                metadata_json=r.metadata_json,
                correlation_id=r.correlation_id,
                created_at=r.created_at,
            )
            for r in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{org_id}/usage")
async def get_usage_summary(
    org_id: UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    svc = OrganizationService(session)
    return await svc.get_usage_summary(org_id=org_id, user_id=current_user.id)
