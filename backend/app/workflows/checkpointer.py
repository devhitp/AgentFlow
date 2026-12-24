"""Persistent SQLAlchemy-backed LangGraph BaseCheckpointSaver.

Uses our existing async SQLAlchemy engine (`asyncpg` on PostgreSQL, `aiosqlite` on SQLite)
and LangGraph's standard `JsonPlusSerializer` so graph checkpoints and human-approval
interrupts survive worker crashes and process restarts without introducing a separate
`psycopg` connection pool.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
)
from sqlalchemy import and_, delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.langgraph_checkpoint import LangGraphCheckpoint, LangGraphCheckpointWrite


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AsyncSQLAlchemyCheckpointSaver(BaseCheckpointSaver[str]):
    """Durable async checkpointer storing LangGraph state in relational tables."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        super().__init__()
        self._session_factory = session_factory

    def get_next_version(self, current: str | None, channel: None) -> str:
        if current is None:
            current_v = 0
        elif isinstance(current, int):
            current_v = current
        else:
            current_v = int(str(current).split(".")[0])
        next_v = current_v + 1
        return f"{next_v:032}.{0:016}"

    def _row_to_tuple(
        self,
        row: LangGraphCheckpoint,
        write_rows: Sequence[LangGraphCheckpointWrite],
    ) -> CheckpointTuple:
        if ":" in row.type:
            cp_type, meta_type = row.type.split(":", 1)
        else:
            cp_type, meta_type = row.type, "json"
        checkpoint: Checkpoint = self.serde.loads_typed((cp_type, row.checkpoint_blob))
        metadata: CheckpointMetadata = self.serde.loads_typed((meta_type, row.metadata_blob))
        pending_writes = [
            (
                wr.task_id,
                wr.channel,
                self.serde.loads_typed((wr.type, wr.value_blob)),
            )
            for wr in sorted(write_rows, key=lambda r: (r.task_id, r.idx))
        ]
        parent_config: RunnableConfig | None = None
        if row.parent_checkpoint_id:
            parent_config = {
                "configurable": {
                    "thread_id": row.thread_id,
                    "checkpoint_ns": row.checkpoint_ns,
                    "checkpoint_id": row.parent_checkpoint_id,
                }
            }
        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": row.thread_id,
                    "checkpoint_ns": row.checkpoint_ns,
                    "checkpoint_id": row.checkpoint_id,
                }
            },
            checkpoint=checkpoint,
            metadata=metadata,
            parent_config=parent_config,
            pending_writes=pending_writes,
        )

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        checkpoint_id = get_checkpoint_id(config)

        async with self._session_factory() as session:
            if checkpoint_id:
                stmt = select(LangGraphCheckpoint).where(
                    LangGraphCheckpoint.thread_id == thread_id,
                    LangGraphCheckpoint.checkpoint_ns == checkpoint_ns,
                    LangGraphCheckpoint.checkpoint_id == checkpoint_id,
                )
            else:
                stmt = (
                    select(LangGraphCheckpoint)
                    .where(
                        LangGraphCheckpoint.thread_id == thread_id,
                        LangGraphCheckpoint.checkpoint_ns == checkpoint_ns,
                    )
                    .order_by(desc(LangGraphCheckpoint.checkpoint_id))
                    .limit(1)
                )

            row = (await session.execute(stmt)).scalar_one_or_none()
            if row is None:
                return None

            writes_stmt = select(LangGraphCheckpointWrite).where(
                LangGraphCheckpointWrite.thread_id == row.thread_id,
                LangGraphCheckpointWrite.checkpoint_ns == row.checkpoint_ns,
                LangGraphCheckpointWrite.checkpoint_id == row.checkpoint_id,
            )
            write_rows = list((await session.execute(writes_stmt)).scalars().all())
            return self._row_to_tuple(row, write_rows)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        async with self._session_factory() as session:
            conditions = []
            if config is not None:
                cfg = config.get("configurable", {})
                if "thread_id" in cfg:
                    conditions.append(LangGraphCheckpoint.thread_id == str(cfg["thread_id"]))
                if "checkpoint_ns" in cfg:
                    conditions.append(
                        LangGraphCheckpoint.checkpoint_ns == str(cfg["checkpoint_ns"])
                    )
                if "checkpoint_id" in cfg and cfg["checkpoint_id"]:
                    conditions.append(
                        LangGraphCheckpoint.checkpoint_id == str(cfg["checkpoint_id"])
                    )
            if before is not None:
                before_id = get_checkpoint_id(before)
                if before_id:
                    conditions.append(LangGraphCheckpoint.checkpoint_id < before_id)

            stmt = select(LangGraphCheckpoint)
            if conditions:
                stmt = stmt.where(and_(*conditions))
            stmt = stmt.order_by(desc(LangGraphCheckpoint.checkpoint_id))

            rows = list((await session.execute(stmt)).scalars().all())
            emitted = 0
            for row in rows:
                writes_stmt = select(LangGraphCheckpointWrite).where(
                    LangGraphCheckpointWrite.thread_id == row.thread_id,
                    LangGraphCheckpointWrite.checkpoint_ns == row.checkpoint_ns,
                    LangGraphCheckpointWrite.checkpoint_id == row.checkpoint_id,
                )
                write_rows = list((await session.execute(writes_stmt)).scalars().all())
                cp_tuple = self._row_to_tuple(row, write_rows)
                if filter and not all(cp_tuple.metadata.get(k) == v for k, v in filter.items()):
                    continue
                yield cp_tuple
                emitted += 1
                if limit is not None and emitted >= limit:
                    break

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        parent_checkpoint_id = config["configurable"].get("checkpoint_id")
        checkpoint_id = str(checkpoint["id"])

        cp_type, cp_blob = self.serde.dumps_typed(checkpoint)
        meta_type, meta_blob = self.serde.dumps_typed(metadata)
        packed_type = f"{cp_type}:{meta_type}"

        async with self._session_factory() as session:
            existing = await session.get(
                LangGraphCheckpoint,
                (thread_id, checkpoint_ns, checkpoint_id),
            )
            if existing is None:
                session.add(
                    LangGraphCheckpoint(
                        thread_id=thread_id,
                        checkpoint_ns=checkpoint_ns,
                        checkpoint_id=checkpoint_id,
                        parent_checkpoint_id=str(parent_checkpoint_id)
                        if parent_checkpoint_id
                        else None,
                        type=packed_type,
                        checkpoint_blob=cp_blob,
                        metadata_blob=meta_blob,
                        created_at=_utc_now(),
                    )
                )
            else:
                existing.type = packed_type
                existing.checkpoint_blob = cp_blob
                existing.metadata_blob = meta_blob
            await session.commit()

        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        checkpoint_id = str(config["configurable"]["checkpoint_id"])

        async with self._session_factory() as session:
            for idx, (channel, value) in enumerate(writes):
                val_type, val_blob = self.serde.dumps_typed(value)
                existing = await session.get(
                    LangGraphCheckpointWrite,
                    (thread_id, checkpoint_ns, checkpoint_id, task_id, idx),
                )
                if existing is None:
                    session.add(
                        LangGraphCheckpointWrite(
                            thread_id=thread_id,
                            checkpoint_ns=checkpoint_ns,
                            checkpoint_id=checkpoint_id,
                            task_id=task_id,
                            idx=idx,
                            channel=channel,
                            type=val_type,
                            value_blob=val_blob,
                            task_path=task_path,
                            created_at=_utc_now(),
                        )
                    )
                else:
                    existing.channel = channel
                    existing.type = val_type
                    existing.value_blob = val_blob
                    existing.task_path = task_path
            await session.commit()

    async def adelete_thread(self, thread_id: str) -> None:
        async with self._session_factory() as session:
            await session.execute(
                delete(LangGraphCheckpointWrite).where(
                    LangGraphCheckpointWrite.thread_id == thread_id
                )
            )
            await session.execute(
                delete(LangGraphCheckpoint).where(LangGraphCheckpoint.thread_id == thread_id)
            )
            await session.commit()

    async def cleanup_expired_checkpoints(self, *, retention_days: int) -> int:
        """Delete checkpoints older than retention_days to enforce storage hygiene."""
        cutoff = _utc_now() - timedelta(days=retention_days)
        async with self._session_factory() as session:
            await session.execute(
                delete(LangGraphCheckpointWrite).where(LangGraphCheckpointWrite.created_at < cutoff)
            )
            res = await session.execute(
                delete(LangGraphCheckpoint).where(LangGraphCheckpoint.created_at < cutoff)
            )
            await session.commit()
            return int(res.rowcount or 0)

    # Sync interface intentionally unsupported in async-only FastAPI/worker runtime.
    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        raise NotImplementedError("Use aget_tuple() with AsyncSQLAlchemyCheckpointSaver")

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        raise NotImplementedError("Use alist() with AsyncSQLAlchemyCheckpointSaver")

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        raise NotImplementedError("Use aput() with AsyncSQLAlchemyCheckpointSaver")

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        raise NotImplementedError("Use aput_writes() with AsyncSQLAlchemyCheckpointSaver")

    def delete_thread(self, thread_id: str) -> None:
        raise NotImplementedError("Use adelete_thread() with AsyncSQLAlchemyCheckpointSaver")
