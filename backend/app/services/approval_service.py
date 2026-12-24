"""Service layer for owner-scoped human-in-the-loop workflow approvals."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models.workflow import Workflow
from app.models.workflow_execution import WorkflowExecution
from app.models.workflow_execution_approval import ApprovalStatus, WorkflowExecutionApproval
from app.workflows.events import ExecutionEventRecorder
from app.workflows.persistence import WorkflowPersistenceService
from app.workflows.queue import RetryPolicyConfig, WorkflowJobQueue


def _approval_not_found() -> AppError:
    return AppError(
        "Approval request not found",
        code="approval_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


class ApprovalService:
    """Manages secure, idempotent approval decisions and atomic workflow resumption."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        retry_policy: RetryPolicyConfig | None = None,
    ) -> None:
        self._session = session
        self._queue = WorkflowJobQueue(session, policy=retry_policy)
        self._persistence = WorkflowPersistenceService(session)
        self._events = ExecutionEventRecorder(session)

    async def _get_owned_approval(
        self, *, owner_id: UUID, approval_id: UUID
    ) -> WorkflowExecutionApproval:
        stmt = select(WorkflowExecutionApproval).where(
            WorkflowExecutionApproval.id == approval_id,
            WorkflowExecutionApproval.owner_id == owner_id,
        )
        approval = (await self._session.execute(stmt)).scalar_one_or_none()
        if approval is None:
            raise _approval_not_found()
        return approval

    async def _get_workflow_names(self, owner_id: UUID, workflow_ids: set[UUID]) -> dict[UUID, str]:
        if not workflow_ids:
            return {}
        stmt = select(Workflow.id, Workflow.name).where(
            Workflow.id.in_(workflow_ids),
            Workflow.owner_id == owner_id,
        )
        return {wid: name for wid, name in (await self._session.execute(stmt)).all()}

    async def _expire_if_needed(self, approval: WorkflowExecutionApproval) -> bool:
        if approval.status != "pending" or approval.expires_at is None:
            return False
        if _as_utc(approval.expires_at) > datetime.now(UTC):
            return False

        now = datetime.now(UTC)
        approval.status = "expired"
        approval.decided_at = now
        approval.updated_at = now

        execution = await self._session.get(WorkflowExecution, approval.workflow_execution_id)
        if execution is not None and execution.status in ("awaiting_approval", "queued", "running"):
            execution.status = "failed"
            execution.current_node_key = None
            execution.error_code = "approval_expired"
            execution.error_message = "Approval request expired before a decision was submitted."
            execution.completed_at = now
            execution.updated_at = now

        step = await self._persistence.get_step_for_node(
            workflow_execution_id=approval.workflow_execution_id,
            node_key=approval.node_key,
        )
        if step is not None and step.status == "awaiting_approval":
            step.status = "failed"
            step.error_code = "approval_expired"
            step.error_message = "Approval request expired before a decision was submitted."
            step.completed_at = now

        await self._queue.cancel_jobs_for_execution(
            workflow_execution_id=approval.workflow_execution_id,
            reason="Approval request expired",
            commit=False,
        )
        await self._session.commit()
        await self._session.refresh(approval)
        return True

    async def list_approvals(
        self,
        *,
        owner_id: UUID,
        status_filter: ApprovalStatus | None = "pending",
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[WorkflowExecutionApproval], int, dict[UUID, str]]:
        conditions = [WorkflowExecutionApproval.owner_id == owner_id]
        if status_filter is not None:
            conditions.append(WorkflowExecutionApproval.status == status_filter)

        total = int(
            (
                await self._session.execute(
                    select(func.count()).select_from(WorkflowExecutionApproval).where(*conditions)
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self._session.execute(
                    select(WorkflowExecutionApproval)
                    .where(*conditions)
                    .order_by(desc(WorkflowExecutionApproval.created_at))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        # Opportunistically mark expired pending rows.
        for row in rows:
            await self._expire_if_needed(row)
        wf_names = await self._get_workflow_names(owner_id, {r.workflow_id for r in rows})
        return rows, total, wf_names

    async def get_approval(
        self, *, owner_id: UUID, approval_id: UUID
    ) -> tuple[WorkflowExecutionApproval, str | None]:
        approval = await self._get_owned_approval(owner_id=owner_id, approval_id=approval_id)
        await self._expire_if_needed(approval)
        wf_names = await self._get_workflow_names(owner_id, {approval.workflow_id})
        return approval, wf_names.get(approval.workflow_id)

    async def approve(
        self,
        *,
        owner_id: UUID,
        approval_id: UUID,
        comment: str | None = None,
    ) -> tuple[WorkflowExecutionApproval, str | None]:
        """Idempotently approve a pending request and enqueue a durable resume job."""
        approval = await self._get_owned_approval(owner_id=owner_id, approval_id=approval_id)
        if await self._expire_if_needed(approval):
            raise AppError(
                "Approval request has expired.",
                code="approval_expired",
                status_code=status.HTTP_409_CONFLICT,
            )

        wf_names = await self._get_workflow_names(owner_id, {approval.workflow_id})
        wf_name = wf_names.get(approval.workflow_id)

        # Idempotent repeat approval returns existing decision without duplicate resume.
        if approval.status == "approved":
            return approval, wf_name

        if approval.status != "pending":
            raise AppError(
                f"Cannot approve request in status '{approval.status}'.",
                code="invalid_approval_transition",
                status_code=status.HTTP_409_CONFLICT,
            )

        execution = await self._session.get(WorkflowExecution, approval.workflow_execution_id)
        if execution is None or execution.owner_id != owner_id:
            raise _approval_not_found()
        if execution.status in ("cancel_requested", "cancelled"):
            raise AppError(
                "Cannot approve a cancelled workflow execution.",
                code="workflow_cancelled",
                status_code=status.HTTP_409_CONFLICT,
            )
        if execution.status != "awaiting_approval":
            raise AppError(
                f"Execution is in status '{execution.status}', not awaiting approval.",
                code="invalid_execution_state",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = datetime.now(UTC)
        approval.status = "approved"
        approval.decision = "approved"
        approval.decision_comment = comment
        approval.reviewer_id = owner_id
        approval.decided_at = now
        approval.updated_at = now

        execution.status = "queued"
        execution.paused_at = None
        execution.updated_at = now

        job = await self._queue.enqueue_job(
            workflow_execution_id=execution.id,
            owner_id=owner_id,
            job_type="resume",
            resume_payload={
                "approval_id": str(approval.id),
                "decision": "approved",
                "comment": comment,
            },
            max_attempts=execution.max_attempts,
            commit=False,
        )
        await self._events.record(
            execution_id=execution.id,
            workflow_id=execution.workflow_id,
            owner_id=owner_id,
            job_id=job.id,
            event_type="approval_decided",
            metadata={"decision": "approved", "node_key": approval.node_key},
            commit=False,
        )
        await self._session.commit()
        await self._session.refresh(approval)
        return approval, wf_name

    async def reject(
        self,
        *,
        owner_id: UUID,
        approval_id: UUID,
        comment: str | None = None,
    ) -> tuple[WorkflowExecutionApproval, str | None]:
        """Idempotently reject a pending request and terminate the workflow execution."""
        approval = await self._get_owned_approval(owner_id=owner_id, approval_id=approval_id)
        if await self._expire_if_needed(approval):
            raise AppError(
                "Approval request has expired.",
                code="approval_expired",
                status_code=status.HTTP_409_CONFLICT,
            )

        wf_names = await self._get_workflow_names(owner_id, {approval.workflow_id})
        wf_name = wf_names.get(approval.workflow_id)

        if approval.status == "rejected":
            return approval, wf_name

        if approval.status != "pending":
            raise AppError(
                f"Cannot reject request in status '{approval.status}'.",
                code="invalid_approval_transition",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = datetime.now(UTC)
        reason = comment or "Human reviewer rejected the approval request."
        approval.status = "rejected"
        approval.decision = "rejected"
        approval.decision_comment = comment
        approval.reviewer_id = owner_id
        approval.decided_at = now
        approval.updated_at = now

        execution = await self._session.get(WorkflowExecution, approval.workflow_execution_id)
        if execution is not None and execution.owner_id == owner_id:
            if execution.status not in ("succeeded", "failed", "cancelled"):
                execution.status = "failed"
                execution.current_node_key = None
                execution.paused_at = None
                execution.error_code = "approval_rejected"
                execution.error_message = reason[:500]
                execution.completed_at = now
                execution.updated_at = now

            step = await self._persistence.get_step_for_node(
                workflow_execution_id=execution.id,
                node_key=approval.node_key,
            )
            if step is not None and step.status == "awaiting_approval":
                step.status = "failed"
                step.error_code = "approval_rejected"
                step.error_message = reason[:500]
                step.completed_at = now

            await self._queue.cancel_jobs_for_execution(
                workflow_execution_id=execution.id,
                reason=reason,
                commit=False,
            )
            await self._events.record(
                execution_id=execution.id,
                workflow_id=execution.workflow_id,
                owner_id=owner_id,
                event_type="approval_decided",
                metadata={"decision": "rejected", "node_key": approval.node_key},
                commit=False,
            )

        await self._session.commit()
        await self._session.refresh(approval)
        return approval, wf_name
