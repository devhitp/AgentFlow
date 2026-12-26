"""Independent durable workflow background worker process.

Usage (from backend/):
    python -m app.worker
    python -m app.worker --concurrency 4 --poll-interval 0.5
    python -m app.worker --once
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import socket
import uuid
from contextlib import suppress

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, log_context
from app.core.metrics import MetricsRegistry
from app.db.session import DatabaseManager
from app.embeddings import EmbeddingProvider, build_embedding_provider
from app.evaluations.queue import EvaluationJobQueue
from app.evaluations.runner import EvaluationRunLimits, EvaluationRunner
from app.knowledge.ingestion import DocumentIngestionPipeline, IngestionConfig
from app.knowledge.retrieval import (
    KnowledgeRetrievalService,
    PgVectorRetrievalRepository,
    VectorRetrievalRepository,
)
from app.models.evaluation_job import EvaluationJob
from app.models.workflow_execution_job import WorkflowExecutionJob
from app.providers import ModelProvider, OllamaClient, OllamaProvider
from app.services.agent import AgentService
from app.services.execution import AgentExecutionService, ExecutionLimits
from app.services.knowledge_service import KnowledgeService
from app.services.memory_service import MemoryService
from app.services.operations_service import WorkerHeartbeatService
from app.services.tools import ToolBindingService
from app.services.workflow_definition import WorkflowDefinitionService
from app.services.workflow_execution import WorkflowExecutionService, WorkflowRunLimits
from app.tools import ToolExecutor, ToolRegistry, create_default_registry
from app.workflows.checkpointer import AsyncSQLAlchemyCheckpointSaver
from app.workflows.queue import RetryPolicyConfig, WorkflowJobQueue
from app.workflows.validation import WorkflowValidationLimits, WorkflowValidationService

logger = logging.getLogger(__name__)


def _default_worker_id() -> str:
    host = socket.gethostname()
    return f"worker-{host}-{os.getpid()}-{uuid.uuid4().hex[:8]}"


class WorkflowWorker:
    """Claims durable workflow jobs from the DB, renews leases, and executes via LangGraph."""

    def __init__(
        self,
        *,
        settings: Settings,
        db_manager: DatabaseManager | None = None,
        providers: dict[str, ModelProvider] | None = None,
        embedding_provider: EmbeddingProvider | None = None,
        vector_repository: VectorRetrievalRepository | None = None,
        tool_registry: ToolRegistry | None = None,
        worker_id: str | None = None,
        concurrency: int | None = None,
        poll_interval_seconds: float | None = None,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._settings = settings
        self._owns_db = db_manager is None
        self._db = db_manager if db_manager is not None else DatabaseManager(settings)
        self._owns_providers = providers is None
        self._providers = providers if providers is not None else self._build_providers(settings)
        self._owns_embedder = embedding_provider is None
        self._embedding_provider = (
            embedding_provider
            if embedding_provider is not None
            else build_embedding_provider(settings)
        )
        self._vector_repository = vector_repository
        self._tool_registry = tool_registry or create_default_registry()
        self._tool_executor = ToolExecutor(
            self._tool_registry,
            default_timeout_seconds=settings.tool_default_timeout_seconds,
            max_argument_bytes=settings.tool_max_argument_bytes,
            max_output_bytes=settings.tool_max_output_bytes,
        )
        self._checkpointer = AsyncSQLAlchemyCheckpointSaver(self._db.session_factory)
        self._retry_policy = RetryPolicyConfig(
            lease_duration_seconds=settings.worker_lease_duration_seconds,
            max_attempts=settings.worker_max_attempts,
            retry_base_seconds=settings.worker_retry_base_seconds,
            retry_max_seconds=settings.worker_retry_max_seconds,
        )
        self.worker_id = worker_id or _default_worker_id()
        self._concurrency = concurrency or settings.worker_concurrency
        self._poll_interval = (
            poll_interval_seconds
            if poll_interval_seconds is not None
            else settings.worker_poll_interval_seconds
        )
        self._stop_event = asyncio.Event()
        self._active_tasks: set[asyncio.Task[None]] = set()
        self._semaphore = asyncio.Semaphore(self._concurrency)
        # Process-local registry; separate from API process MetricsRegistry unless shared.
        self._metrics = metrics if metrics is not None else MetricsRegistry()

    @property
    def metrics(self) -> MetricsRegistry:
        return self._metrics

    @staticmethod
    def _build_providers(settings: Settings) -> dict[str, ModelProvider]:
        client = OllamaClient(
            base_url=settings.ollama_base_url,
            timeout_seconds=settings.ollama_timeout_seconds,
            connect_timeout_seconds=settings.ollama_connect_timeout_seconds,
        )
        return {"ollama": OllamaProvider(client)}

    def request_shutdown(self) -> None:
        self._stop_event.set()

    def _build_agent_execution_service(self, session) -> AgentExecutionService:
        agent_service = AgentService(session=session)
        tool_binding_service = ToolBindingService(
            session=session,
            agent_service=agent_service,
            registry=self._tool_registry,
        )
        repo = self._vector_repository or PgVectorRetrievalRepository(session)
        retrieval_service = KnowledgeRetrievalService(
            embedding_provider=self._embedding_provider,
            repository=repo,
        )
        ingestion_pipeline = DocumentIngestionPipeline(
            session=session,
            embedding_provider=self._embedding_provider,
            config=IngestionConfig(
                max_file_bytes=self._settings.knowledge_max_file_bytes,
                max_extracted_chars=self._settings.knowledge_max_extracted_chars,
                chunk_size_chars=self._settings.knowledge_chunk_size_chars,
                chunk_overlap_chars=self._settings.knowledge_chunk_overlap_chars,
                max_chunks_per_document=self._settings.knowledge_max_chunks_per_document,
                embedding_batch_size=self._settings.embedding_batch_size,
            ),
        )
        knowledge_service = KnowledgeService(
            session=session,
            agent_service=agent_service,
            ingestion_pipeline=ingestion_pipeline,
            retrieval_service=retrieval_service,
        )
        memory_service = MemoryService(
            session=session,
            agent_service=agent_service,
            embedding_provider=self._embedding_provider,
        )
        return AgentExecutionService(
            session=session,
            agent_service=agent_service,
            providers=self._providers,
            tool_binding_service=tool_binding_service,
            tool_registry=self._tool_registry,
            tool_executor=self._tool_executor,
            knowledge_service=knowledge_service,
            retrieval_service=retrieval_service,
            memory_service=memory_service,
            limits=ExecutionLimits(
                max_rounds=self._settings.tool_max_rounds,
                max_calls_per_execution=self._settings.tool_max_calls_per_execution,
                max_context_bytes=self._settings.tool_max_context_bytes,
                knowledge_top_k=self._settings.knowledge_default_top_k,
                knowledge_similarity_threshold=self._settings.knowledge_default_similarity_threshold,
                knowledge_max_context_bytes=self._settings.knowledge_max_context_bytes,
                memory_top_k=self._settings.memory_default_top_k,
                memory_max_context_bytes=self._settings.memory_max_context_bytes,
            ),
        )

    def _build_execution_service(self, session) -> WorkflowExecutionService:
        agent_exec_service = self._build_agent_execution_service(session)
        validator = WorkflowValidationService(
            WorkflowValidationLimits(
                max_nodes=self._settings.workflow_max_nodes,
                max_edges=self._settings.workflow_max_edges,
            )
        )
        def_service = WorkflowDefinitionService(session=session, validator=validator)
        return WorkflowExecutionService(
            session=session,
            definition_service=def_service,
            validator=validator,
            agent_execution_service=agent_exec_service,
            checkpointer=self._checkpointer,
            retry_policy=self._retry_policy,
            limits=WorkflowRunLimits(
                max_agent_steps=self._settings.workflow_max_agent_steps,
                max_duration_seconds=self._settings.workflow_max_duration_seconds,
                max_input_bytes=self._settings.workflow_max_input_bytes,
                max_state_bytes=self._settings.workflow_max_state_bytes,
                recursion_limit=self._settings.workflow_recursion_limit,
                max_attempts=self._settings.worker_max_attempts,
            ),
        )

    async def _heartbeat_loop(self, job_id: uuid.UUID, done_event: asyncio.Event) -> None:
        interval = min(
            self._settings.worker_heartbeat_interval_seconds,
            max(0.2, self._settings.worker_lease_duration_seconds / 3.0),
        )
        while not done_event.is_set():
            try:
                await asyncio.wait_for(done_event.wait(), timeout=interval)
                return
            except TimeoutError:
                pass
            async with self._db.session_factory() as hb_session:
                queue = WorkflowJobQueue(hb_session, policy=self._retry_policy)
                renewed = await queue.renew_lease(job_id=job_id, worker_id=self.worker_id)
                if not renewed:
                    return

    async def _beat(
        self,
        *,
        status: str,
        current_job_id: uuid.UUID | None = None,
        current_execution_id: uuid.UUID | None = None,
        inc_processed: int = 0,
        inc_failed: int = 0,
    ) -> None:
        try:
            async with self._db.session_factory() as hb_session:
                await WorkerHeartbeatService(hb_session).beat(
                    worker_id=self.worker_id,
                    status=status,  # type: ignore[arg-type]
                    current_job_id=current_job_id,
                    current_execution_id=current_execution_id,
                    inc_processed=inc_processed,
                    inc_failed=inc_failed,
                )
        except Exception:
            logger.debug("Worker heartbeat update failed", exc_info=True)

    async def _execute_claimed_job(self, job_id: uuid.UUID) -> None:
        done_event = asyncio.Event()
        hb_task = asyncio.create_task(self._heartbeat_loop(job_id, done_event))
        failed = False
        exec_id: uuid.UUID | None = None
        try:
            async with self._db.session_factory() as session:
                job = await session.get(WorkflowExecutionJob, job_id)
                if job is None:
                    return
                exec_id = job.workflow_execution_id
                await self._beat(
                    status="busy",
                    current_job_id=job_id,
                    current_execution_id=exec_id,
                )
                with log_context(
                    worker_id=self.worker_id,
                    job_id=job_id,
                    execution_id=exec_id,
                    user_id=job.owner_id,
                ):
                    service = self._build_execution_service(session)
                    await service.execute_job(job=job, worker_id=self.worker_id)
        except Exception:
            failed = True
            raise
        finally:
            done_event.set()
            hb_task.cancel()
            with suppress(asyncio.CancelledError):
                await hb_task
            await self._beat(
                status="idle",
                inc_processed=0 if failed else 1,
                inc_failed=1 if failed else 0,
            )

    async def _eval_heartbeat_loop(self, job_id: uuid.UUID, done_event: asyncio.Event) -> None:
        interval = min(
            self._settings.worker_heartbeat_interval_seconds,
            max(0.2, self._settings.worker_lease_duration_seconds / 3.0),
        )
        while not done_event.is_set():
            try:
                await asyncio.wait_for(done_event.wait(), timeout=interval)
                return
            except TimeoutError:
                pass
            async with self._db.session_factory() as hb_session:
                queue = EvaluationJobQueue(hb_session, policy=self._retry_policy)
                if not await queue.renew_lease(job_id=job_id, worker_id=self.worker_id):
                    return

    async def _execute_claimed_eval_job(self, job_id: uuid.UUID) -> None:
        done_event = asyncio.Event()
        hb_task = asyncio.create_task(self._eval_heartbeat_loop(job_id, done_event))
        failed = False
        cancelled_shutdown = False
        try:
            async with self._db.session_factory() as session:
                job = await session.get(EvaluationJob, job_id)
                if job is None:
                    return
                run_id = job.run_id
                owner_id = job.owner_id
                queue = EvaluationJobQueue(session, policy=self._retry_policy)
                await queue.mark_job_running(job_id=job_id, worker_id=self.worker_id)

            await self._beat(status="busy", current_job_id=job_id, current_execution_id=run_id)
            with log_context(
                worker_id=self.worker_id,
                job_id=job_id,
                execution_id=run_id,
                user_id=owner_id,
            ):
                runner = EvaluationRunner(
                    session_factory=self._db.session_factory,
                    agent_exec_service_factory=self._build_agent_execution_service,
                    providers=self._providers,
                    limits=EvaluationRunLimits(
                        max_cases_per_run=self._settings.eval_max_cases_per_run,
                        case_concurrency=self._settings.eval_case_concurrency,
                        case_timeout_seconds=self._settings.eval_case_timeout_seconds,
                        run_timeout_seconds=self._settings.eval_run_timeout_seconds,
                        judge_max_retries=self._settings.eval_judge_max_retries,
                        max_input_bytes=self._settings.eval_max_input_bytes,
                        max_output_bytes=self._settings.eval_max_output_bytes,
                    ),
                    metrics=self._metrics,
                )
                finished_run = await runner.execute_run(run_id=run_id)

            async with self._db.session_factory() as session:
                queue = EvaluationJobQueue(session, policy=self._retry_policy)
                if finished_run.status == "cancelled":
                    await queue.cancel_jobs_for_run(
                        run_id=run_id,
                        reason="Evaluation run was cancelled.",
                        commit=True,
                    )
                else:
                    await queue.complete_job(job_id=job_id, worker_id=self.worker_id)
        except asyncio.CancelledError:
            cancelled_shutdown = True
            async with self._db.session_factory() as session:
                queue = EvaluationJobQueue(session, policy=self._retry_policy)
                requeued, _, _ = await queue.fail_or_retry_job(
                    job_id=job_id,
                    worker_id=self.worker_id,
                    error_code="worker_shutdown_cancelled",
                    error_message="Worker shutdown interrupted evaluation job; requeued for retry.",
                )
                if requeued:
                    self._metrics.inc_queue_retry()
            raise
        except Exception:
            failed = True
            logger.exception("Evaluation job failed job=%s", job_id)
            async with self._db.session_factory() as session:
                queue = EvaluationJobQueue(session, policy=self._retry_policy)
                requeued, _, _ = await queue.fail_or_retry_job(
                    job_id=job_id,
                    worker_id=self.worker_id,
                    error_code="eval_worker_error",
                    error_message="An unexpected error occurred while executing evaluation job.",
                )
                if requeued:
                    self._metrics.inc_queue_retry()
        finally:
            done_event.set()
            hb_task.cancel()
            with suppress(asyncio.CancelledError):
                await hb_task
            await self._beat(
                status="idle",
                inc_processed=0 if (failed or cancelled_shutdown) else 1,
                inc_failed=1 if failed else 0,
            )

    async def run_once(self) -> bool:
        """Recover expired leases and claim+execute at most one available job."""
        async with self._db.session_factory() as hb_session:
            await WorkerHeartbeatService(hb_session).register_worker(
                worker_id=self.worker_id,
                concurrency=self._concurrency,
            )
        async with self._db.session_factory() as session:
            queue = WorkflowJobQueue(session, policy=self._retry_policy)
            await queue.recover_expired_leases()
            job = await queue.claim_next_job(worker_id=self.worker_id)
            if job is not None:
                job_id = job.id
                is_eval = False
            else:
                eval_queue = EvaluationJobQueue(session, policy=self._retry_policy)
                await eval_queue.recover_expired_leases()
                eval_job = await eval_queue.claim_next_job(worker_id=self.worker_id)
                if eval_job is None:
                    await self._beat(status="stopped")
                    return False
                job_id = eval_job.id
                is_eval = True

        if is_eval:
            await self._execute_claimed_eval_job(job_id)
        else:
            await self._execute_claimed_job(job_id)
        await self._beat(status="stopped")
        return True

    async def run_forever(self) -> None:
        """Poll continuously until request_shutdown() is called, draining active tasks."""
        logger.info(
            "Starting AgentFlow worker id=%s concurrency=%d poll=%.2fs",
            self.worker_id,
            self._concurrency,
            self._poll_interval,
        )
        async with self._db.session_factory() as hb_session:
            await WorkerHeartbeatService(hb_session).register_worker(
                worker_id=self.worker_id,
                concurrency=self._concurrency,
            )
        try:
            while not self._stop_event.is_set():
                async with self._db.session_factory() as session:
                    queue = WorkflowJobQueue(session, policy=self._retry_policy)
                    requeued, failed = await queue.recover_expired_leases()
                    if requeued or failed:
                        self._metrics.inc_lease_recovery(requeued + failed)
                        logger.info(
                            "Recovered expired workflow leases requeued=%d failed=%d",
                            requeued,
                            failed,
                        )
                    eval_queue = EvaluationJobQueue(session, policy=self._retry_policy)
                    ev_requeued, ev_failed = await eval_queue.recover_expired_leases()
                    if ev_requeued or ev_failed:
                        self._metrics.inc_lease_recovery(ev_requeued + ev_failed)
                        logger.info(
                            "Recovered expired eval leases requeued=%d failed=%d",
                            ev_requeued,
                            ev_failed,
                        )
                await self._beat(status="busy" if self._active_tasks else "idle")

                await self._semaphore.acquire()
                is_eval_job = False
                try:
                    async with self._db.session_factory() as session:
                        queue = WorkflowJobQueue(session, policy=self._retry_policy)
                        job = await queue.claim_next_job(worker_id=self.worker_id)
                        if job is None:
                            eval_queue = EvaluationJobQueue(session, policy=self._retry_policy)
                            eval_job = await eval_queue.claim_next_job(worker_id=self.worker_id)
                            if eval_job is not None:
                                job = eval_job  # type: ignore[assignment]
                                is_eval_job = True
                except Exception:
                    self._semaphore.release()
                    logger.exception("Error while polling durable job queues")
                    await asyncio.sleep(self._poll_interval)
                    continue

                if job is None:
                    self._semaphore.release()
                    with suppress(TimeoutError):
                        await asyncio.wait_for(self._stop_event.wait(), timeout=self._poll_interval)
                    continue

                job_id = job.id

                async def _run_and_release(
                    bound_job_id: uuid.UUID = job_id,
                    bound_is_eval: bool = is_eval_job,
                ) -> None:
                    try:
                        if bound_is_eval:
                            await self._execute_claimed_eval_job(bound_job_id)
                        else:
                            await self._execute_claimed_job(bound_job_id)
                    except Exception:
                        logger.exception("Unhandled worker error for job=%s", bound_job_id)
                    finally:
                        self._semaphore.release()

                task = asyncio.create_task(_run_and_release())
                self._active_tasks.add(task)
                task.add_done_callback(self._active_tasks.discard)
        finally:
            if self._active_tasks:
                logger.info("Draining %d active worker task(s)...", len(self._active_tasks))
                await asyncio.gather(*self._active_tasks, return_exceptions=True)
            await self.close()

    async def close(self) -> None:
        with suppress(Exception):
            await self._beat(status="stopped")
        if self._owns_providers:
            for provider in self._providers.values():
                await provider.close()
        if self._owns_embedder:
            await self._embedding_provider.close()
        if self._owns_db:
            await self._db.dispose()
        logger.info("Worker stopped id=%s", self.worker_id)


async def _main() -> None:
    parser = argparse.ArgumentParser(description="AgentFlow durable workflow worker")
    parser.add_argument("--once", action="store_true", help="Process at most one job and exit")
    parser.add_argument("--concurrency", type=int, default=None, help="Max concurrent jobs")
    parser.add_argument(
        "--poll-interval", type=float, default=None, help="Seconds between queue polls"
    )
    parser.add_argument("--worker-id", type=str, default=None, help="Explicit worker identifier")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level, log_format=settings.resolved_log_format())
    worker = WorkflowWorker(
        settings=settings,
        worker_id=args.worker_id,
        concurrency=args.concurrency,
        poll_interval_seconds=args.poll_interval,
    )

    if args.once:
        try:
            processed = await worker.run_once()
            logger.info("Worker --once finished (processed=%s)", processed)
        finally:
            await worker.close()
        return

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(sig, worker.request_shutdown)

    await worker.run_forever()


if __name__ == "__main__":
    asyncio.run(_main())
