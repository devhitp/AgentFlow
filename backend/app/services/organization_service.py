"""Service layer for organizations, RBAC permission enforcement, quotas, and audit logging."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import status
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.logging import request_id_var, sanitize_log_fields
from app.core.providers import SUPPORTED_PROVIDERS
from app.models.agent import Agent
from app.models.audit_log import AuditLog
from app.models.execution import AgentExecution
from app.models.organization import ORG_ROLES, Organization, OrganizationMember
from app.models.user import User
from app.models.workflow import Workflow
from app.models.workflow_execution import WorkflowExecution

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "owner": frozenset(
        {
            "org:read",
            "org:update",
            "org:delete",
            "member:read",
            "member:manage",
            "audit:read",
            "resource:read",
            "resource:write",
        }
    ),
    "admin": frozenset(
        {
            "org:read",
            "org:update",
            "member:read",
            "member:manage",
            "audit:read",
            "resource:read",
            "resource:write",
        }
    ),
    "developer": frozenset(
        {
            "org:read",
            "member:read",
            "resource:read",
            "resource:write",
        }
    ),
    "viewer": frozenset(
        {
            "org:read",
            "member:read",
            "resource:read",
        }
    ),
}

_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])?$")


def _org_not_found() -> AppError:
    """Uniform 404 prevents leaking existence of other tenants' organizations."""
    return AppError(
        "Organization not found",
        code="organization_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, frozenset())


class OrganizationService:
    """Enforces strict tenant isolation, RBAC, quota tracking, and sanitized audit logs."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record_audit(
        self,
        *,
        organization_id: UUID | None,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLog:
        cleaned = sanitize_log_fields(metadata) if metadata else None
        corr = request_id_var.get()
        entry = AuditLog(
            organization_id=organization_id,
            actor_id=actor_id,
            action=action[:64],
            resource_type=resource_type[:48],
            resource_id=resource_id[:128] if resource_id else None,
            metadata_json=cleaned,
            correlation_id=corr[:128] if corr else None,
        )
        self._session.add(entry)
        return entry

    async def _require_membership(
        self,
        *,
        org_id: UUID,
        user_id: UUID,
        permission: str,
    ) -> tuple[Organization, OrganizationMember]:
        stmt = (
            select(Organization, OrganizationMember)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(
                Organization.id == org_id,
                OrganizationMember.user_id == user_id,
            )
        )
        row = (await self._session.execute(stmt)).first()
        if row is None:
            raise _org_not_found()
        org, member = row[0], row[1]
        if not has_permission(member.role, permission):
            raise AppError(
                f"Role '{member.role}' lacks required permission '{permission}'.",
                code="insufficient_org_permission",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return org, member

    def _validate_providers(self, providers: list[str] | None) -> list[str] | None:
        if providers is None:
            return None
        cleaned: list[str] = []
        for p in providers:
            name = p.strip().lower()
            if name not in SUPPORTED_PROVIDERS:
                raise AppError(
                    f"Unsupported provider '{name}' in allowed_providers.",
                    code="unsupported_provider",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            if name not in cleaned:
                cleaned.append(name)
        return cleaned

    async def create_organization(
        self,
        *,
        creator_id: UUID,
        name: str,
        slug: str,
        max_agents: int = 50,
        max_workflows: int = 50,
        max_daily_executions: int = 500,
        allowed_providers: list[str] | None = None,
    ) -> tuple[Organization, str]:
        norm_slug = slug.strip().lower()
        if not _SLUG_RE.match(norm_slug):
            raise AppError(
                "Slug must be lowercase alphanumeric with optional single hyphens (1-80 chars).",
                code="invalid_organization_slug",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        validated_providers = self._validate_providers(allowed_providers)

        org = Organization(
            name=name.strip(),
            slug=norm_slug,
            max_agents=max_agents,
            max_workflows=max_workflows,
            max_daily_executions=max_daily_executions,
            allowed_providers_json=validated_providers,
            created_by_id=creator_id,
        )
        self._session.add(org)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise AppError(
                "An organization with these details already exists.",
                code="organization_already_exists",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        self._session.add(
            OrganizationMember(organization_id=org.id, user_id=creator_id, role="owner")
        )
        await self.record_audit(
            organization_id=org.id,
            actor_id=creator_id,
            action="organization_created",
            resource_type="organization",
            resource_id=str(org.id),
            metadata={"slug": org.slug, "name": org.name},
        )
        await self._session.commit()
        await self._session.refresh(org)
        return org, "owner"

    async def list_organizations(self, *, user_id: UUID) -> list[tuple[Organization, str]]:
        stmt = (
            select(Organization, OrganizationMember.role)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(OrganizationMember.user_id == user_id)
            .order_by(desc(Organization.created_at))
        )
        return [(row[0], str(row[1])) for row in (await self._session.execute(stmt)).all()]

    async def get_organization(self, *, org_id: UUID, user_id: UUID) -> tuple[Organization, str]:
        org, member = await self._require_membership(
            org_id=org_id, user_id=user_id, permission="org:read"
        )
        return org, member.role

    async def update_organization(
        self,
        *,
        org_id: UUID,
        user_id: UUID,
        updates: dict[str, Any],
    ) -> tuple[Organization, str]:
        org, member = await self._require_membership(
            org_id=org_id, user_id=user_id, permission="org:update"
        )
        changed: dict[str, Any] = {}
        if "name" in updates and updates["name"] is not None:
            org.name = updates["name"].strip()
            changed["name"] = org.name
        for field in ("max_agents", "max_workflows", "max_daily_executions"):
            if field in updates and updates[field] is not None:
                setattr(org, field, int(updates[field]))
                changed[field] = int(updates[field])
        if "allowed_providers" in updates:
            org.allowed_providers_json = self._validate_providers(updates["allowed_providers"])
            changed["allowed_providers"] = org.allowed_providers_json

        if changed:
            await self.record_audit(
                organization_id=org.id,
                actor_id=user_id,
                action="organization_updated",
                resource_type="organization",
                resource_id=str(org.id),
                metadata=changed,
            )
            await self._session.commit()
            await self._session.refresh(org)
        return org, member.role

    async def delete_organization(self, *, org_id: UUID, user_id: UUID) -> None:
        org, _ = await self._require_membership(
            org_id=org_id, user_id=user_id, permission="org:delete"
        )
        await self.record_audit(
            organization_id=org.id,
            actor_id=user_id,
            action="organization_deleted",
            resource_type="organization",
            resource_id=str(org.id),
            metadata={"slug": org.slug, "organization_id": str(org.id)},
        )
        await self._session.delete(org)
        await self._session.commit()

    async def list_members(
        self, *, org_id: UUID, user_id: UUID
    ) -> list[tuple[OrganizationMember, str]]:
        await self._require_membership(org_id=org_id, user_id=user_id, permission="member:read")
        stmt = (
            select(OrganizationMember, User.email)
            .join(User, User.id == OrganizationMember.user_id)
            .where(OrganizationMember.organization_id == org_id)
            .order_by(OrganizationMember.created_at.asc())
        )
        return [(row[0], str(row[1])) for row in (await self._session.execute(stmt)).all()]

    async def add_member(
        self,
        *,
        org_id: UUID,
        actor_id: UUID,
        email: str,
        role: str,
    ) -> tuple[OrganizationMember, str]:
        if role not in ORG_ROLES:
            raise AppError("Invalid role.", code="invalid_role", status_code=422)
        org, _ = await self._require_membership(
            org_id=org_id, user_id=actor_id, permission="member:manage"
        )
        target_user = (
            await self._session.execute(select(User).where(User.email == email.strip().lower()))
        ).scalar_one_or_none()
        if target_user is None:
            raise AppError(
                "No registered user found with that email address.",
                code="user_not_found",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        existing = (
            await self._session.execute(
                select(OrganizationMember).where(
                    OrganizationMember.organization_id == org.id,
                    OrganizationMember.user_id == target_user.id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise AppError(
                "User is already a member of this organization.",
                code="member_already_exists",
                status_code=status.HTTP_409_CONFLICT,
            )
        member = OrganizationMember(organization_id=org.id, user_id=target_user.id, role=role)
        self._session.add(member)
        await self._session.flush()
        await self.record_audit(
            organization_id=org.id,
            actor_id=actor_id,
            action="member_added",
            resource_type="organization_member",
            resource_id=str(member.id),
            metadata={"target_user_id": str(target_user.id), "role": role},
        )
        await self._session.commit()
        await self._session.refresh(member)
        return member, target_user.email

    async def _lock_organization(self, org_id: UUID) -> Organization:
        """Lock the organization row to serialize last-owner mutations.

        Always acquire this lock before any OrganizationMember mutation that
        could change the owner count, preventing TOCTOU races between the
        owner-count check and the write. Lock ordering: organization row first,
        then member rows, to avoid deadlocks.
        """
        result = await self._session.execute(
            select(Organization).where(Organization.id == org_id).with_for_update()
        )
        org = result.scalar_one_or_none()
        if org is None:
            raise _org_not_found()
        return org

    async def _owner_count(self, org_id: UUID) -> int:
        """Count owners while locking owner member rows.

        The caller must already hold the organization lock
        (``_lock_organization``); this additionally locks owner rows so
        concurrent transactions cannot pass the same count check.
        """
        result = await self._session.execute(
            select(OrganizationMember.id)
            .where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.role == "owner",
            )
            .with_for_update()
        )
        return len(result.scalars().all())

    async def update_member_role(
        self,
        *,
        org_id: UUID,
        actor_id: UUID,
        member_id: UUID,
        new_role: str,
    ) -> tuple[OrganizationMember, str]:
        if new_role not in ORG_ROLES:
            raise AppError("Invalid role.", code="invalid_role", status_code=422)
        await self._require_membership(org_id=org_id, user_id=actor_id, permission="member:manage")
        # Serialize last-owner mutations on the organization row before reading
        # or mutating any member, preventing TOCTOU races.
        await self._lock_organization(org_id)
        row = (
            await self._session.execute(
                select(OrganizationMember, User.email)
                .join(User, User.id == OrganizationMember.user_id)
                .where(
                    OrganizationMember.id == member_id,
                    OrganizationMember.organization_id == org_id,
                )
                .with_for_update()
            )
        ).first()
        if row is None:
            raise AppError("Member not found", code="member_not_found", status_code=404)
        member, email = row[0], str(row[1])
        if member.role == "owner" and new_role != "owner" and await self._owner_count(org_id) <= 1:
            raise AppError(
                "Cannot demote the last owner of an organization.",
                code="cannot_remove_last_owner",
                status_code=status.HTTP_409_CONFLICT,
            )
        prev_role = member.role
        member.role = new_role
        await self.record_audit(
            organization_id=org_id,
            actor_id=actor_id,
            action="member_role_updated",
            resource_type="organization_member",
            resource_id=str(member.id),
            metadata={"previous_role": prev_role, "new_role": new_role},
        )
        await self._session.commit()
        await self._session.refresh(member)
        return member, email

    async def remove_member(self, *, org_id: UUID, actor_id: UUID, member_id: UUID) -> None:
        await self._require_membership(org_id=org_id, user_id=actor_id, permission="member:manage")
        # Serialize last-owner mutations on the organization row before reading
        # or mutating any member, preventing TOCTOU races.
        await self._lock_organization(org_id)
        member = (
            await self._session.execute(
                select(OrganizationMember)
                .where(
                    OrganizationMember.id == member_id,
                    OrganizationMember.organization_id == org_id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if member is None:
            raise AppError("Member not found", code="member_not_found", status_code=404)
        if member.role == "owner" and await self._owner_count(org_id) <= 1:
            raise AppError(
                "Cannot remove the last owner of an organization.",
                code="cannot_remove_last_owner",
                status_code=status.HTTP_409_CONFLICT,
            )
        await self.record_audit(
            organization_id=org_id,
            actor_id=actor_id,
            action="member_removed",
            resource_type="organization_member",
            resource_id=str(member.id),
            metadata={"removed_user_id": str(member.user_id), "role": member.role},
        )
        await self._session.delete(member)
        await self._session.commit()

    async def list_audit_logs(
        self, *, org_id: UUID, user_id: UUID, limit: int = 50, offset: int = 0
    ) -> tuple[list[AuditLog], int]:
        await self._require_membership(org_id=org_id, user_id=user_id, permission="audit:read")
        total = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(AuditLog)
                    .where(AuditLog.organization_id == org_id)
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self._session.execute(
                    select(AuditLog)
                    .where(AuditLog.organization_id == org_id)
                    .order_by(desc(AuditLog.created_at), desc(AuditLog.id))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def get_usage_summary(self, *, org_id: UUID, user_id: UUID) -> dict[str, Any]:
        org, _ = await self._require_membership(
            org_id=org_id, user_id=user_id, permission="org:read"
        )
        member_ids = list(
            (
                await self._session.execute(
                    select(OrganizationMember.user_id).where(
                        OrganizationMember.organization_id == org.id
                    )
                )
            )
            .scalars()
            .all()
        )
        since = datetime.now(UTC) - timedelta(hours=24)
        agents_count = int(
            (
                await self._session.execute(
                    select(func.count()).select_from(Agent).where(Agent.owner_id.in_(member_ids))
                )
            ).scalar_one()
        )
        workflows_count = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(Workflow)
                    .where(Workflow.owner_id.in_(member_ids))
                )
            ).scalar_one()
        )
        agent_execs_24h = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(AgentExecution)
                    .where(
                        AgentExecution.owner_id.in_(member_ids),
                        AgentExecution.created_at >= since,
                    )
                )
            ).scalar_one()
        )
        wf_execs_24h = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(WorkflowExecution)
                    .where(
                        WorkflowExecution.owner_id.in_(member_ids),
                        WorkflowExecution.created_at >= since,
                    )
                )
            ).scalar_one()
        )
        return {
            "organization_id": org.id,
            "member_count": len(member_ids),
            "agents_used": agents_count,
            "max_agents": org.max_agents,
            "workflows_used": workflows_count,
            "max_workflows": org.max_workflows,
            "daily_executions_used": agent_execs_24h + wf_execs_24h,
            "max_daily_executions": org.max_daily_executions,
            "allowed_providers": org.allowed_providers_json,
        }
