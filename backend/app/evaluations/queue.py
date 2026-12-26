"""Database-backed durable evaluation job queue with leases, recovery, and SKIP LOCKED."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, asc, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.evaluations.aggregation import compute_run_summary_metrics
from app.models.evaluation_case_result import EvaluationCaseResult
from app.models.evaluation_job import EvaluationJob
from app.models.evaluation_run import EvaluationRun
from app.workflows.queue import RetryPolicyConfig, compute_backoff_seconds

# Note: "worker_shutdown_cancelled" is intentionally retryable so graceful
# worker restarts requeue in-progress evaluation jobs instead of failing them.
NON_RETRYABLE_EVAL_ERRORS: frozenset[str] = frozenset(
    {
        "eval_cancelled",
        "run_cancelled",
        "workflow_eval_unsupported",
        "agent_inactive",
        "unsupported_provider",
        "model_not_available",
    }
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


class EvaluationJobQueue:
    """Dialect-aware durable queue backed exclusively by `evaluation_jobs`.

    Completely isolated from `workflow_execution_jobs` so evaluation batches never
    interfere with workflow claiming or leases.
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
        run_id: UUID,
        owner_id: UUID,
        max_attempts: int | None = None,
        commit: bool = False,
    ) -> EvaluationJob:
        now = _utc_now()
        job = EvaluationJob(
            run_id=run_id,
            owner_id=owner_id,
            status="queued",
            attempt_count=0,
            max_attempts=max_attempts if max_attempts is not None else self._policy.max_attempts,
            available_at=now,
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

    async def claim_next_job(self, *, worker_id: str) -> EvaluationJob | None:
        now = _utc_now()
        lease_until = now + timedelta(seconds=self._policy.lease_duration_seconds)
        eligible_filter = or_(
            and_(EvaluationJob.status == "queued", EvaluationJob.available_at <= now),
            and_(
                EvaluationJob.status.in_(("claimed", "running")),
                EvaluationJob.lease_expires_at.is_not(None),
                EvaluationJob.lease_expires_at < now,
            ),
        )

        if self._is_postgres():
            stmt = (
                select(EvaluationJob)
                .where(eligible_filter)
                .order_by(asc(EvaluationJob.available_at), asc(EvaluationJob.created_at))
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

        candidate_ids = list(
            (
                await self._session.execute(
                    select(EvaluationJob.id)
                    .where(eligible_filter)
                    .order_by(asc(EvaluationJob.available_at), asc(EvaluationJob.created_at))
                    .limit(5)
                )
            )
            .scalars()
            .all()
        )
        for candidate_id in candidate_ids:
            upd = (
                update(EvaluationJob)
                .where(EvaluationJob.id == candidate_id, eligible_filter)
                .values(
                    status="claimed",
                    worker_id=worker_id,
                    lease_expires_at=lease_until,
                    heartbeat_at=now,
                    attempt_count=EvaluationJob.attempt_count + 1,
                    updated_at=now,
                )
            )
            res = await self._session.execute(upd)
            if res.rowcount == 1:
                await self._session.commit()
                return await self._session.get(EvaluationJob, candidate_id)

        await self._session.rollback()
        return None

    async def mark_job_running(self, *, job_id: UUID, worker_id: str) -> bool:
        now = _utc_now()
        lease_until = now + timedelta(seconds=self._policy.lease_duration_seconds)
        res = await self._session.execute(
            update(EvaluationJob)
            .where(
                EvaluationJob.id == job_id,
                EvaluationJob.worker_id == worker_id,
                EvaluationJob.status == "claimed",
            )
            .values(
                status="running",
                heartbeat_at=now,
                lease_expires_at=lease_until,
                updated_at=now,
            )
        )
        await self._session.commit()
        return res.rowcount == 1

    async def renew_lease(self, *, job_id: UUID, worker_id: str) -> bool:
        now = _utc_now()
        lease_until = now + timedelta(seconds=self._policy.lease_duration_seconds)
        res = await self._session.execute(
            update(EvaluationJob)
            .where(
                EvaluationJob.id == job_id,
                EvaluationJob.worker_id == worker_id,
                EvaluationJob.status.in_(("claimed", "running")),
            )
            .values(heartbeat_at=now, lease_expires_at=lease_until, updated_at=now)
        )
        await self._session.commit()
        return res.rowcount == 1

    async def complete_job(self, *, job_id: UUID, worker_id: str) -> None:
        now = _utc_now()
        await self._session.execute(
            update(EvaluationJob)
            .where(
                EvaluationJob.id == job_id,
                EvaluationJob.worker_id == worker_id,
                EvaluationJob.status.in_(("claimed", "running")),
            )
            .values(
                status="completed",
                lease_expires_at=None,
                completed_at=now,
                updated_at=now,
            )
        )
        await self._session.commit()

    async def cancel_jobs_for_run(
        self,
        *,
        run_id: UUID,
        reason: str = "Evaluation run was cancelled",
        commit: bool = False,
    ) -> int:
        now = _utc_now()
        res = await self._session.execute(
            update(EvaluationJob)
            .where(
                EvaluationJob.run_id == run_id,
                EvaluationJob.status.in_(("queued", "claimed", "running")),
            )
            .values(
                status="cancelled",
                lease_expires_at=None,
                last_error_code="eval_cancelled",
                last_error_message=reason[:500],
                completed_at=now,
                updated_at=now,
            )
        )
        if commit:
            await self._session.commit()
        return int(res.rowcount or 0)

    async def _sync_run_terminal_failure(
        self,
        *,
        run_id: UUID,
        error_code: str,
        error_message: str,
        now: datetime,
    ) -> None:
        run = await self._session.get(EvaluationRun, run_id)
        if run is None or run.status in ("succeeded", "failed", "partial", "cancelled"):
            return
        results = list(
            (
                await self._session.execute(
                    select(EvaluationCaseResult)
                    .where(EvaluationCaseResult.run_id == run_id)
                    .order_by(EvaluationCaseResult.case_key)
                )
            )
            .scalars()
            .all()
        )
        summary = compute_run_summary_metrics(results)
        run.completed_cases = summary["completed_cases"]
        run.passed_cases = summary["passed_cases"]
        run.failed_cases = summary["failed_cases"]
        run.error_cases = summary["error_cases"]
        run.summary_metrics_json = summary
        if run.total_cases > 0 and summary["error_cases"] == run.total_cases:
            run.status = "failed"
        elif summary["completed_cases"] > 0:
            run.status = "partial"
        else:
            run.status = "failed"
        run.error_code = error_code[:64]
        run.error_message = error_message[:500]
        run.completed_at = run.completed_at or now
        run.updated_at = now

    async def fail_or_retry_job(
        self,
        *,
        job_id: UUID,
        worker_id: str,
        error_code: str,
        error_message: str,
    ) -> tuple[bool, int, int]:
        job = await self._session.get(EvaluationJob, job_id)
        if job is None or job.worker_id != worker_id:
            return False, 0, 0

        now = _utc_now()
        code = error_code[:64]
        msg = error_message.strip()[:500]

        parent_run = await self._session.get(EvaluationRun, job.run_id)
        if parent_run is not None and (
            parent_run.cancel_requested_at is not None or parent_run.status == "cancelled"
        ):
            job.status = "cancelled"
            job.lease_expires_at = None
            job.last_error_code = "eval_cancelled"
            job.last_error_message = "Evaluation run was cancelled; job not retried."
            job.completed_at = now
            job.updated_at = now
            await self._session.commit()
            return False, job.attempt_count, job.max_attempts

        if code not in NON_RETRYABLE_EVAL_ERRORS and job.attempt_count < job.max_attempts:
            delay = compute_backoff_seconds(
                job.attempt_count,
                base_seconds=self._policy.retry_base_seconds,
                max_seconds=self._policy.retry_max_seconds,
            )
            job.status = "queued"
            job.worker_id = None
            job.lease_expires_at = None
            job.available_at = now + timedelta(seconds=delay)
            job.last_error_code = code
            job.last_error_message = msg
            job.updated_at = now
            await self._session.commit()
            return True, job.attempt_count, job.max_attempts

        job.status = "failed"
        job.lease_expires_at = None
        job.last_error_code = code
        job.last_error_message = msg
        job.completed_at = now
        job.updated_at = now
        await self._sync_run_terminal_failure(
            run_id=job.run_id,
            error_code=code,
            error_message=msg,
            now=now,
        )
        await self._session.commit()
        return False, job.attempt_count, job.max_attempts

    async def recover_expired_leases(self) -> tuple[int, int]:
        now = _utc_now()
        expired_filter = and_(
            EvaluationJob.status.in_(("claimed", "running")),
            EvaluationJob.lease_expires_at.is_not(None),
            EvaluationJob.lease_expires_at < now,
        )
        requeued = 0
        failed = 0

        if self._is_postgres():
            stmt = (
                select(EvaluationJob)
                .where(expired_filter)
                .order_by(asc(EvaluationJob.lease_expires_at))
                .with_for_update(skip_locked=True)
            )
            expired = list((await self._session.execute(stmt)).scalars().all())
            for job in expired:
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
                    job.last_error_message = "Worker lease expired; evaluation job requeued."
                    job.updated_at = now
                    requeued += 1
                else:
                    msg = "Worker lease expired and maximum recovery attempts were exhausted."
                    job.status = "failed"
                    job.lease_expires_at = None
                    job.last_error_code = "worker_recovery_exhausted"
                    job.last_error_message = msg
                    job.completed_at = now
                    job.updated_at = now
                    await self._sync_run_terminal_failure(
                        run_id=job.run_id,
                        error_code="worker_recovery_exhausted",
                        error_message=msg,
                        now=now,
                    )
                    failed += 1
            if expired:
                await self._session.commit()
            return requeued, failed

        candidate_rows = (
            await self._session.execute(
                select(
                    EvaluationJob.id,
                    EvaluationJob.run_id,
                    EvaluationJob.attempt_count,
                    EvaluationJob.max_attempts,
                )
                .where(expired_filter)
                .order_by(asc(EvaluationJob.lease_expires_at))
            )
        ).all()
        for job_id, run_id, attempt_count, max_attempts in candidate_rows:
            if attempt_count < max_attempts:
                delay = compute_backoff_seconds(
                    attempt_count,
                    base_seconds=self._policy.retry_base_seconds,
                    max_seconds=self._policy.retry_max_seconds,
                )
                res = await self._session.execute(
                    update(EvaluationJob)
                    .where(EvaluationJob.id == job_id, expired_filter)
                    .values(
                        status="queued",
                        worker_id=None,
                        lease_expires_at=None,
                        available_at=now + timedelta(seconds=delay),
                        last_error_code="worker_lease_expired",
                        last_error_message="Worker lease expired; evaluation job requeued.",
                        updated_at=now,
                    )
                )
                if res.rowcount == 1:
                    requeued += 1
            else:
                msg = "Worker lease expired and maximum recovery attempts were exhausted."
                res = await self._session.execute(
                    update(EvaluationJob)
                    .where(EvaluationJob.id == job_id, expired_filter)
                    .values(
                        status="failed",
                        lease_expires_at=None,
                        last_error_code="worker_recovery_exhausted",
                        last_error_message=msg,
                        completed_at=now,
                        updated_at=now,
                    )
                )
                if res.rowcount == 1:
                    await self._sync_run_terminal_failure(
                        run_id=run_id,
                        error_code="worker_recovery_exhausted",
                        error_message=msg,
                        now=now,
                    )
                    failed += 1
        if requeued or failed:
            await self._session.commit()
        return requeued, failed
