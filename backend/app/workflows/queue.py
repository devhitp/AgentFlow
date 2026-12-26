"""Database-backed durable workflow execution queue with leases, heartbeats, and recovery."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, asc, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workflow_execution_job import JobType, WorkflowExecutionJob

# Errors that must never be automatically retried.
NON_RETRYABLE_ERROR_CODES: frozenset[str] = frozenset(
    {
        "invalid_workflow",
        "invalid_workflow_node",
        "invalid_workflow_agent",
        "workflow_agent_inactive",
        "workflow_inactive",
        "workflow_input_limit_exceeded",
        "workflow_state_limit_exceeded",
        "workflow_step_limit_exceeded",
        "workflow_recursion_limit_exceeded",
        "workflow_routing_error",
        "workflow_no_matching_route",
        "invalid_prompt_template",
        "invalid_condition_field",
        "invalid_condition_operator",
        "agent_inactive",
        "unsupported_provider",
        "model_not_available",
        "model_does_not_support_tools",
        "authentication_required",
        "invalid_credentials",
        "approval_rejected",
        "approval_expired",
        "workflow_cancelled",
        "workflow_execution_not_found",
        "workflow_not_found",
    }
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def compute_backoff_seconds(
    attempt_count: int,
    *,
    base_seconds: float = 2.0,
    max_seconds: float = 60.0,
) -> float:
    """Compute bounded exponential retry delay for a failed attempt."""
    exponent = max(0, attempt_count - 1)
    return min(base_seconds * (2**exponent), max_seconds)


def is_retryable_error(error_code: str) -> bool:
    """Return True only when an error is eligible for bounded automatic retry."""
    return error_code not in NON_RETRYABLE_ERROR_CODES


@dataclass(frozen=True, slots=True)
class RetryPolicyConfig:
    """Server-enforced lease, retry, and backoff configuration."""

    lease_duration_seconds: float = 60.0
    max_attempts: int = 3
    retry_base_seconds: float = 2.0
    retry_max_seconds: float = 60.0


class WorkflowJobQueue:
    """Dialect-aware durable queue backed by `workflow_execution_jobs`.

    - On PostgreSQL: uses transactional `SELECT ... FOR UPDATE SKIP LOCKED` to guarantee
      multiple workers never claim the same job simultaneously.
    - On SQLite: uses an atomic conditional `UPDATE ... WHERE id = (...)` checking status
      and lease expiration. SQLite is supported for local development and deterministic
      tests, NOT for multi-host production concurrency guarantees.
    """

    def __init__(
        self,
        session: AsyncSession,
        *,
        policy: RetryPolicyConfig | None = None,
    ) -> None:
        self._session = session
        self._policy = policy or RetryPolicyConfig()

    def _is_postgres(self) -> bool:
        bind = self._session.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"

    async def enqueue_job(
        self,
        *,
        workflow_execution_id: UUID,
        owner_id: UUID,
        job_type: JobType = "start",
        resume_payload: dict[str, Any] | None = None,
        priority: int = 0,
        max_attempts: int | None = None,
        available_at: datetime | None = None,
        commit: bool = False,
    ) -> WorkflowExecutionJob:
        """Persist a new queued job. Call with commit=False inside a parent transaction."""
        now = _utc_now()
        job = WorkflowExecutionJob(
            workflow_execution_id=workflow_execution_id,
            owner_id=owner_id,
            job_type=job_type,
            resume_payload_json=resume_payload,
            status="queued",
            priority=priority,
            attempt_count=0,
            max_attempts=max_attempts if max_attempts is not None else self._policy.max_attempts,
            available_at=available_at or now,
            created_at=now,
            updated_at=now,
        )
        self._session.add(job)
        if commit:
            await self._session.commit()
            await self._session.refresh(job)
        else:
            await self._session.flush()
        return job

    async def claim_next_job(self, *, worker_id: str) -> WorkflowExecutionJob | None:
        """Atomically claim the next ready job (or reclaim an expired leased job)."""
        now = _utc_now()
        lease_until = now + timedelta(seconds=self._policy.lease_duration_seconds)

        eligible_filter = or_(
            and_(
                WorkflowExecutionJob.status == "queued",
                WorkflowExecutionJob.available_at <= now,
            ),
            and_(
                WorkflowExecutionJob.status.in_(("claimed", "running")),
                WorkflowExecutionJob.lease_expires_at.is_not(None),
                WorkflowExecutionJob.lease_expires_at < now,
            ),
        )

        if self._is_postgres():
            stmt = (
                select(WorkflowExecutionJob)
                .where(eligible_filter)
                .order_by(
                    asc(WorkflowExecutionJob.priority),
                    asc(WorkflowExecutionJob.available_at),
                    asc(WorkflowExecutionJob.created_at),
                )
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            job = (await self._session.execute(stmt)).scalar_one_or_none()
            if job is None:
                await self._session.rollback()
                return None

            job.status = "claimed"
            job.worker_id = worker_id
            job.lease_expires_at = lease_until
            job.heartbeat_at = now
            job.attempt_count += 1
            job.updated_at = now
            await self._session.commit()
            await self._session.refresh(job)
            return job

        # SQLite fallback: find candidate IDs and conditionally claim one.
        candidate_stmt = (
            select(WorkflowExecutionJob.id)
            .where(eligible_filter)
            .order_by(
                asc(WorkflowExecutionJob.priority),
                asc(WorkflowExecutionJob.available_at),
                asc(WorkflowExecutionJob.created_at),
            )
            .limit(5)
        )
        candidate_ids = list((await self._session.execute(candidate_stmt)).scalars().all())
        for candidate_id in candidate_ids:
            upd = (
                update(WorkflowExecutionJob)
                .where(WorkflowExecutionJob.id == candidate_id, eligible_filter)
                .values(
                    status="claimed",
                    worker_id=worker_id,
                    lease_expires_at=lease_until,
                    heartbeat_at=now,
                    attempt_count=WorkflowExecutionJob.attempt_count + 1,
                    updated_at=now,
                )
            )
            result = await self._session.execute(upd)
            if result.rowcount == 1:
                await self._session.commit()
                job = await self._session.get(WorkflowExecutionJob, candidate_id)
                return job

        await self._session.rollback()
        return None

    async def mark_job_running(self, *, job_id: UUID, worker_id: str) -> bool:
        """Transition a claimed job owned by worker_id into running."""
        now = _utc_now()
        lease_until = now + timedelta(seconds=self._policy.lease_duration_seconds)
        upd = (
            update(WorkflowExecutionJob)
            .where(
                WorkflowExecutionJob.id == job_id,
                WorkflowExecutionJob.worker_id == worker_id,
                WorkflowExecutionJob.status == "claimed",
            )
            .values(
                status="running",
                heartbeat_at=now,
                lease_expires_at=lease_until,
                updated_at=now,
            )
        )
        res = await self._session.execute(upd)
        await self._session.commit()
        return res.rowcount == 1

    async def renew_lease(self, *, job_id: UUID, worker_id: str) -> bool:
        """Extend the worker lease and update heartbeat timestamp for an active job."""
        now = _utc_now()
        lease_until = now + timedelta(seconds=self._policy.lease_duration_seconds)
        upd = (
            update(WorkflowExecutionJob)
            .where(
                WorkflowExecutionJob.id == job_id,
                WorkflowExecutionJob.worker_id == worker_id,
                WorkflowExecutionJob.status.in_(("claimed", "running")),
            )
            .values(
                heartbeat_at=now,
                lease_expires_at=lease_until,
                updated_at=now,
            )
        )
        res = await self._session.execute(upd)
        await self._session.commit()
        return res.rowcount == 1

    async def complete_job(self, *, job_id: UUID, worker_id: str) -> None:
        """Mark a job completed and release worker lease."""
        now = _utc_now()
        upd = (
            update(WorkflowExecutionJob)
            .where(
                WorkflowExecutionJob.id == job_id,
                WorkflowExecutionJob.worker_id == worker_id,
                WorkflowExecutionJob.status.in_(("claimed", "running")),
            )
            .values(
                status="completed",
                lease_expires_at=None,
                completed_at=now,
                updated_at=now,
            )
        )
        await self._session.execute(upd)
        await self._session.commit()

    async def cancel_job(
        self,
        *,
        job_id: UUID,
        worker_id: str | None = None,
        reason: str = "Workflow execution was cancelled",
    ) -> None:
        now = _utc_now()
        conditions = [WorkflowExecutionJob.id == job_id]
        if worker_id is not None:
            conditions.append(WorkflowExecutionJob.worker_id == worker_id)
        conditions.append(WorkflowExecutionJob.status.in_(("queued", "claimed", "running")))
        upd = (
            update(WorkflowExecutionJob)
            .where(*conditions)
            .values(
                status="cancelled",
                lease_expires_at=None,
                last_error_code="workflow_cancelled",
                last_error_message=reason[:500],
                completed_at=now,
                updated_at=now,
            )
        )
        await self._session.execute(upd)
        await self._session.commit()

    async def cancel_jobs_for_execution(
        self,
        *,
        workflow_execution_id: UUID,
        reason: str = "Workflow execution was cancelled",
        commit: bool = False,
    ) -> int:
        """Cancel all queued/claimed/running jobs belonging to a workflow execution."""
        now = _utc_now()
        upd = (
            update(WorkflowExecutionJob)
            .where(
                WorkflowExecutionJob.workflow_execution_id == workflow_execution_id,
                WorkflowExecutionJob.status.in_(("queued", "claimed", "running")),
            )
            .values(
                status="cancelled",
                lease_expires_at=None,
                last_error_code="workflow_cancelled",
                last_error_message=reason[:500],
                completed_at=now,
                updated_at=now,
            )
        )
        res = await self._session.execute(upd)
        if commit:
            await self._session.commit()
        return int(res.rowcount or 0)

    async def fail_or_retry_job(
        self,
        *,
        job_id: UUID,
        worker_id: str,
        error_code: str,
        error_message: str,
    ) -> tuple[bool, int, int]:
        """Re-queue with exponential backoff if retryable and attempts remain, else fail.

        Returns `(requeued, attempt_count, max_attempts)`.
        """
        job = await self._session.get(WorkflowExecutionJob, job_id)
        if job is None or job.worker_id != worker_id:
            return False, 0, 0

        now = _utc_now()
        truncated_code = error_code[:64]
        truncated_msg = error_message.strip()[:500]
        attempts = job.attempt_count
        max_attempts = job.max_attempts

        if is_retryable_error(error_code) and attempts < max_attempts:
            delay = compute_backoff_seconds(
                attempts,
                base_seconds=self._policy.retry_base_seconds,
                max_seconds=self._policy.retry_max_seconds,
            )
            job.status = "queued"
            job.worker_id = None
            job.lease_expires_at = None
            job.available_at = now + timedelta(seconds=delay)
            job.last_error_code = truncated_code
            job.last_error_message = truncated_msg
            job.updated_at = now
            await self._session.commit()
            return True, attempts, max_attempts

        job.status = "failed"
        job.lease_expires_at = None
        job.last_error_code = truncated_code
        job.last_error_message = truncated_msg
        job.completed_at = now
        job.updated_at = now
        await self._session.commit()
        return False, attempts, max_attempts

    async def recover_expired_leases(self) -> tuple[int, int]:
        """Inspect expired leases and either re-queue eligible jobs or permanently fail them.

        Uses `FOR UPDATE SKIP LOCKED` on PostgreSQL and conditional UPDATEs on SQLite so
        concurrent workers cannot race on the same expired lease.
        Returns `(requeued_count, failed_count)`.
        """
        now = _utc_now()
        expired_filter = and_(
            WorkflowExecutionJob.status.in_(("claimed", "running")),
            WorkflowExecutionJob.lease_expires_at.is_not(None),
            WorkflowExecutionJob.lease_expires_at < now,
        )
        requeued = 0
        failed = 0

        if self._is_postgres():
            stmt = (
                select(WorkflowExecutionJob)
                .where(expired_filter)
                .order_by(asc(WorkflowExecutionJob.lease_expires_at))
                .with_for_update(skip_locked=True)
            )
            expired_jobs = list((await self._session.execute(stmt)).scalars().all())
            for job in expired_jobs:
                if job.attempt_count < job.max_attempts:
                    delay = compute_backoff_seconds(
                        job.attempt_count,
                        base_seconds=self._policy.retry_base_seconds,
                        max_seconds=self._policy.retry_max_seconds,
                    )
                    job.status = "queued"
                    job.worker_id = None
                    job.lease_expires_at = None
                    job.available_at = now + timedelta(seconds=delay)
                    job.last_error_code = "worker_lease_expired"
                    job.last_error_message = "Worker lease expired; job requeued for recovery."
                    job.updated_at = now
                    requeued += 1
                else:
                    job.status = "failed"
                    job.lease_expires_at = None
                    job.last_error_code = "worker_recovery_exhausted"
                    job.last_error_message = (
                        "Worker lease expired and maximum recovery attempts were exhausted."
                    )
                    job.completed_at = now
                    job.updated_at = now
                    failed += 1
            if expired_jobs:
                await self._session.commit()
            return requeued, failed

        candidate_rows = (
            await self._session.execute(
                select(
                    WorkflowExecutionJob.id,
                    WorkflowExecutionJob.attempt_count,
                    WorkflowExecutionJob.max_attempts,
                )
                .where(expired_filter)
                .order_by(asc(WorkflowExecutionJob.lease_expires_at))
            )
        ).all()
        for job_id, attempt_count, max_attempts in candidate_rows:
            if attempt_count < max_attempts:
                delay = compute_backoff_seconds(
                    attempt_count,
                    base_seconds=self._policy.retry_base_seconds,
                    max_seconds=self._policy.retry_max_seconds,
                )
                res = await self._session.execute(
                    update(WorkflowExecutionJob)
                    .where(WorkflowExecutionJob.id == job_id, expired_filter)
                    .values(
                        status="queued",
                        worker_id=None,
                        lease_expires_at=None,
                        available_at=now + timedelta(seconds=delay),
                        last_error_code="worker_lease_expired",
                        last_error_message="Worker lease expired; job requeued for recovery.",
                        updated_at=now,
                    )
                )
                if res.rowcount == 1:
                    requeued += 1
            else:
                res = await self._session.execute(
                    update(WorkflowExecutionJob)
                    .where(WorkflowExecutionJob.id == job_id, expired_filter)
                    .values(
                        status="failed",
                        lease_expires_at=None,
                        last_error_code="worker_recovery_exhausted",
                        last_error_message=(
                            "Worker lease expired and maximum recovery attempts were exhausted."
                        ),
                        completed_at=now,
                        updated_at=now,
                    )
                )
                if res.rowcount == 1:
                    failed += 1
        if requeued or failed:
            await self._session.commit()
        return requeued, failed
