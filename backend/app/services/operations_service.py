"""Worker heartbeat tracking and owner/admin-scoped operational observability services."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.metrics import MetricsRegistry
from app.db.session import DatabaseManager
from app.models.evaluation_job import EvaluationJob
from app.models.evaluation_run import EvaluationRun
from app.models.worker_heartbeat import WorkerHeartbeat, WorkerStatus
from app.models.workflow_execution import WorkflowExecution
from app.models.workflow_execution_approval import WorkflowExecutionApproval
from app.models.workflow_execution_event import WorkflowExecutionEvent
from app.models.workflow_execution_job import WorkflowExecutionJob
from app.models.workflow_step import WorkflowStep


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


class WorkerHeartbeatService:
    """Persists worker process liveness and detects stale workers."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def register_worker(self, *, worker_id: str, concurrency: int) -> None:
        now = _utc_now()
        row = await self._session.get(WorkerHeartbeat, worker_id)
        if row is None:
            self._session.add(
                WorkerHeartbeat(
                    worker_id=worker_id,
                    status="idle",
                    concurrency=concurrency,
                    processed_jobs=0,
                    failed_jobs=0,
                    started_at=now,
                    last_heartbeat_at=now,
                    stopped_at=None,
                )
            )
        else:
            row.status = "idle"
            row.concurrency = concurrency
            row.current_job_id = None
            row.current_execution_id = None
            row.started_at = now
            row.last_heartbeat_at = now
            row.stopped_at = None
        await self._session.commit()

    async def beat(
        self,
        *,
        worker_id: str,
        status: WorkerStatus,
        current_job_id: UUID | None = None,
        current_execution_id: UUID | None = None,
        inc_processed: int = 0,
        inc_failed: int = 0,
    ) -> None:
        now = _utc_now()
        row = await self._session.get(WorkerHeartbeat, worker_id)
        if row is None:
            self._session.add(
                WorkerHeartbeat(
                    worker_id=worker_id,
                    status=status,
                    current_job_id=current_job_id,
                    current_execution_id=current_execution_id,
                    processed_jobs=inc_processed,
                    failed_jobs=inc_failed,
                    concurrency=1,
                    started_at=now,
                    last_heartbeat_at=now,
                )
            )
        else:
            row.status = status
            row.current_job_id = current_job_id
            row.current_execution_id = current_execution_id
            row.processed_jobs += inc_processed
            row.failed_jobs += inc_failed
            row.last_heartbeat_at = now
            if status == "stopped":
                row.stopped_at = now
        await self._session.commit()

    async def mark_stopped(self, *, worker_id: str) -> None:
        await self.beat(worker_id=worker_id, status="stopped")

    async def list_workers(self, *, stale_after_seconds: float = 45.0) -> list[dict[str, Any]]:
        now = _utc_now()
        cutoff = now - timedelta(seconds=stale_after_seconds)
        rows = list(
            (
                await self._session.execute(
                    select(WorkerHeartbeat).order_by(desc(WorkerHeartbeat.last_heartbeat_at))
                )
            )
            .scalars()
            .all()
        )
        items: list[dict[str, Any]] = []
        for row in rows:
            hb_at = _as_utc(row.last_heartbeat_at)
            is_stale = row.status != "stopped" and hb_at < cutoff
            effective_status = "stale" if is_stale else row.status
            items.append(
                {
                    "worker_id": row.worker_id,
                    "status": effective_status,
                    "reported_status": row.status,
                    "is_stale": is_stale,
                    "concurrency": row.concurrency,
                    "current_job_id": str(row.current_job_id) if row.current_job_id else None,
                    "current_execution_id": (
                        str(row.current_execution_id) if row.current_execution_id else None
                    ),
                    "processed_jobs": row.processed_jobs,
                    "failed_jobs": row.failed_jobs,
                    "started_at": row.started_at.isoformat(),
                    "last_heartbeat_at": row.last_heartbeat_at.isoformat(),
                    "stopped_at": row.stopped_at.isoformat() if row.stopped_at else None,
                }
            )
        return items


class OperationsService:
    """Computes owner-scoped and admin-scoped operational telemetry safely."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        db_manager: DatabaseManager,
        metrics: MetricsRegistry,
        stale_after_seconds: float = 45.0,
    ) -> None:
        self._session = session
        self._db = db_manager
        self._metrics = metrics
        self._stale_after_seconds = stale_after_seconds
        self._hb = WorkerHeartbeatService(session)

    async def get_execution_analytics(self, *, owner_id: UUID | None = None) -> dict[str, Any]:
        cond = [WorkflowExecution.owner_id == owner_id] if owner_id is not None else []

        rows = (
            await self._session.execute(
                select(WorkflowExecution.status, func.count())
                .where(*cond)
                .group_by(WorkflowExecution.status)
            )
        ).all()
        counts = {status_name: int(cnt) for status_name, cnt in rows}
        total = sum(counts.values())
        succeeded = counts.get("succeeded", 0)
        failed = counts.get("failed", 0)
        cancelled = counts.get("cancelled", 0)
        terminal = succeeded + failed + cancelled

        avg_dur = (
            await self._session.execute(
                select(func.avg(WorkflowExecution.duration_ms)).where(
                    *cond,
                    WorkflowExecution.duration_ms.is_not(None),
                )
            )
        ).scalar_one()

        step_cond = [WorkflowExecution.owner_id == owner_id] if owner_id is not None else []
        avg_step_dur = (
            await self._session.execute(
                select(func.avg(WorkflowStep.duration_ms))
                .join(WorkflowExecution, WorkflowExecution.id == WorkflowStep.workflow_execution_id)
                .where(*step_cond, WorkflowStep.duration_ms.is_not(None))
            )
        ).scalar_one()

        approval_cond = (
            [WorkflowExecutionApproval.owner_id == owner_id] if owner_id is not None else []
        )
        decided_approvals = (
            await self._session.execute(
                select(
                    WorkflowExecutionApproval.created_at,
                    WorkflowExecutionApproval.decided_at,
                )
                .where(*approval_cond, WorkflowExecutionApproval.decided_at.is_not(None))
                .order_by(desc(WorkflowExecutionApproval.decided_at))
                .limit(200)
            )
        ).all()
        wait_ms_values = [
            max(0.0, (_as_utc(decided) - _as_utc(created)).total_seconds() * 1000.0)
            for created, decided in decided_approvals
            if created is not None and decided is not None
        ]
        avg_approval_wait_ms = (
            round(sum(wait_ms_values) / len(wait_ms_values), 2) if wait_ms_values else 0.0
        )

        return {
            "total_executions": total,
            "by_status": counts,
            "success_rate": round((succeeded / terminal) * 100.0, 2) if terminal > 0 else 0.0,
            "failure_rate": round((failed / terminal) * 100.0, 2) if terminal > 0 else 0.0,
            "cancellation_rate": round((cancelled / terminal) * 100.0, 2) if terminal > 0 else 0.0,
            "avg_execution_duration_ms": round(float(avg_dur), 2) if avg_dur is not None else 0.0,
            "avg_step_duration_ms": (
                round(float(avg_step_dur), 2) if avg_step_dur is not None else 0.0
            ),
            "avg_approval_wait_ms": avg_approval_wait_ms,
        }

    async def get_queue_summary(self, *, owner_id: UUID | None = None) -> dict[str, Any]:
        cond = [WorkflowExecutionJob.owner_id == owner_id] if owner_id is not None else []
        rows = (
            await self._session.execute(
                select(WorkflowExecutionJob.status, func.count())
                .where(*cond)
                .group_by(WorkflowExecutionJob.status)
            )
        ).all()
        counts = {status_name: int(cnt) for status_name, cnt in rows}
        now = _utc_now()
        expired_leases = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(WorkflowExecutionJob)
                    .where(
                        *cond,
                        WorkflowExecutionJob.status.in_(("claimed", "running")),
                        WorkflowExecutionJob.lease_expires_at.is_not(None),
                        WorkflowExecutionJob.lease_expires_at < now,
                    )
                )
            ).scalar_one()
        )
        retried_jobs = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(WorkflowExecutionJob)
                    .where(*cond, WorkflowExecutionJob.attempt_count > 1)
                )
            ).scalar_one()
        )
        queued_rows = (
            (
                await self._session.execute(
                    select(WorkflowExecutionJob.created_at)
                    .where(*cond, WorkflowExecutionJob.status == "queued")
                    .limit(200)
                )
            )
            .scalars()
            .all()
        )
        wait_times_ms = [
            max(0.0, (now - _as_utc(created)).total_seconds() * 1000.0)
            for created in queued_rows
            if created is not None
        ]
        avg_wait_ms = round(sum(wait_times_ms) / len(wait_times_ms), 2) if wait_times_ms else 0.0

        return {
            "queued_jobs": counts.get("queued", 0),
            "claimed_jobs": counts.get("claimed", 0),
            "running_jobs": counts.get("running", 0),
            "completed_jobs": counts.get("completed", 0),
            "failed_jobs": counts.get("failed", 0),
            "cancelled_jobs": counts.get("cancelled", 0),
            "expired_leases": expired_leases,
            "retried_jobs": retried_jobs,
            "avg_queue_wait_ms": avg_wait_ms,
        }

    async def list_workers(self) -> list[dict[str, Any]]:
        return await self._hb.list_workers(stale_after_seconds=self._stale_after_seconds)

    async def list_events(
        self,
        *,
        owner_id: UUID | None = None,
        execution_id: UUID | None = None,
        event_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[WorkflowExecutionEvent], int]:
        conditions = []
        if owner_id is not None:
            conditions.append(WorkflowExecutionEvent.owner_id == owner_id)
        if execution_id is not None:
            conditions.append(WorkflowExecutionEvent.execution_id == execution_id)
        if event_type is not None:
            conditions.append(WorkflowExecutionEvent.event_type == event_type)

        total = int(
            (
                await self._session.execute(
                    select(func.count()).select_from(WorkflowExecutionEvent).where(*conditions)
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self._session.execute(
                    select(WorkflowExecutionEvent)
                    .where(*conditions)
                    .order_by(desc(WorkflowExecutionEvent.created_at))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def list_recent_failures(
        self,
        *,
        owner_id: UUID | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        conditions = [WorkflowExecution.status == "failed"]
        if owner_id is not None:
            conditions.append(WorkflowExecution.owner_id == owner_id)
        rows = list(
            (
                await self._session.execute(
                    select(WorkflowExecution)
                    .where(*conditions)
                    .order_by(
                        desc(WorkflowExecution.completed_at),
                        desc(WorkflowExecution.created_at),
                    )
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return [
            {
                "execution_id": str(ex.id),
                "workflow_id": str(ex.workflow_id),
                "error_code": ex.error_code,
                "error_message": ex.error_message,
                "attempt_count": ex.attempt_count,
                "max_attempts": ex.max_attempts,
                "completed_at": ex.completed_at.isoformat() if ex.completed_at else None,
            }
            for ex in rows
        ]

    async def get_evaluation_summary(self) -> dict[str, Any]:
        """Return cross-process DB-backed evaluation run and job queue counts (bounded)."""
        run_rows = (
            await self._session.execute(
                select(EvaluationRun.status, func.count()).group_by(EvaluationRun.status)
            )
        ).all()
        runs_by_status = {str(st): int(cnt) for st, cnt in run_rows}
        job_rows = (
            await self._session.execute(
                select(EvaluationJob.status, func.count()).group_by(EvaluationJob.status)
            )
        ).all()
        jobs_by_status = {str(st): int(cnt) for st, cnt in job_rows}
        return {
            "runs_total": sum(runs_by_status.values()),
            "runs_by_status": runs_by_status,
            "jobs_by_status": jobs_by_status,
        }

    async def build_metrics_snapshot(self) -> dict[str, Any]:
        base = self._metrics.snapshot()
        base["queue"] = await self.get_queue_summary()
        base["workflows"] = await self.get_execution_analytics()
        base["evaluation_db"] = await self.get_evaluation_summary()
        workers = await self.list_workers()
        base["workers"] = {
            "total": len(workers),
            "active": sum(1 for w in workers if w["status"] in ("idle", "busy", "starting")),
            "stale": sum(1 for w in workers if w["is_stale"]),
            "stopped": sum(1 for w in workers if w["status"] == "stopped"),
        }
        base["database_pool"] = self._db.pool_status()
        return base
