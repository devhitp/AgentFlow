"""Bounded, sanitized workflow execution lifecycle event recording and retention."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import request_id_var, sanitize_log_fields
from app.models.workflow_execution_event import ExecutionEventType, WorkflowExecutionEvent

MAX_EVENT_METADATA_BYTES = 2048


def _utc_now() -> datetime:
    return datetime.now(UTC)


def sanitize_event_metadata(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    """Redact prohibited fields and enforce a hard serialized byte limit."""
    if not metadata:
        return None
    cleaned = sanitize_log_fields(metadata)
    serialized = json.dumps(cleaned, default=str)
    if len(serialized.encode("utf-8")) <= MAX_EVENT_METADATA_BYTES:
        return cleaned
    return {"truncated": True, "original_keys": sorted(cleaned.keys())[:20]}


class ExecutionEventRecorder:
    """Appends structured execution events inside the caller's session safely."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(
        self,
        *,
        execution_id: UUID,
        workflow_id: UUID,
        owner_id: UUID,
        event_type: ExecutionEventType,
        job_id: UUID | None = None,
        correlation_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        commit: bool = False,
    ) -> WorkflowExecutionEvent:
        """Persist a single bounded lifecycle event with active request correlation ID."""
        resolved_corr = correlation_id or request_id_var.get()
        event = WorkflowExecutionEvent(
            execution_id=execution_id,
            workflow_id=workflow_id,
            owner_id=owner_id,
            job_id=job_id,
            event_type=event_type,
            correlation_id=resolved_corr[:128] if resolved_corr else None,
            metadata_json=sanitize_event_metadata(metadata),
            created_at=_utc_now(),
        )
        self._session.add(event)
        if commit:
            await self._session.commit()
        else:
            await self._session.flush()
        return event

    async def cleanup_expired_events(self, *, retention_days: int) -> int:
        """Delete execution events older than retention_days."""
        cutoff = _utc_now() - timedelta(days=retention_days)
        res = await self._session.execute(
            delete(WorkflowExecutionEvent).where(WorkflowExecutionEvent.created_at < cutoff)
        )
        await self._session.commit()
        return int(res.rowcount or 0)
