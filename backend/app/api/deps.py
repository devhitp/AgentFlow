"""Reusable FastAPI dependencies for DB, providers, embeddings, RAG, memory, and auth."""

from __future__ import annotations

from collections.abc import AsyncIterator
from ipaddress import ip_address, ip_network
from typing import Annotated

from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.metrics import MetricsRegistry
from app.core.rate_limit import FixedWindowRateLimiter, RateLimitExceeded
from app.db.session import DatabaseManager
from app.embeddings.base import EmbeddingProvider
from app.evaluations.evaluators.registry import (
    EvaluatorRegistry,
    create_default_evaluator_registry,
)
from app.evaluations.runner import EvaluationRunLimits
from app.knowledge.ingestion import DocumentIngestionPipeline, IngestionConfig
from app.knowledge.retrieval import (
    KnowledgeRetrievalService,
    PgVectorRetrievalRepository,
    VectorRetrievalRepository,
)
from app.models.user import User
from app.providers.base import ModelProvider
from app.services.agent import AgentService
from app.services.approval_service import ApprovalService
from app.services.auth import AuthService
from app.services.evaluation_dataset_service import EvaluationDatasetService
from app.services.evaluation_run_service import EvaluationRunService
from app.services.evaluation_suite_service import EvaluationSuiteService
from app.services.execution import AgentExecutionService, ExecutionLimits
from app.services.knowledge_service import KnowledgeService
from app.services.memory_service import MemoryService
from app.services.operations_service import OperationsService
from app.services.tools import ToolBindingService
from app.services.workflow_definition import WorkflowDefinitionService
from app.services.workflow_execution import WorkflowExecutionService, WorkflowRunLimits
from app.tools.executor import ToolExecutor
from app.tools.registry import ToolRegistry
from app.workflows.checkpointer import AsyncSQLAlchemyCheckpointSaver
from app.workflows.queue import RetryPolicyConfig
from app.workflows.validation import WorkflowValidationLimits, WorkflowValidationService

_bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    db_manager: DatabaseManager = request.app.state.db
    async for session in db_manager.session():
        yield session


def get_providers(request: Request) -> dict[str, ModelProvider]:
    return request.app.state.providers


def get_ollama_provider(
    providers: Annotated[dict[str, ModelProvider], Depends(get_providers)],
) -> ModelProvider:
    return providers["ollama"]


def get_embedding_provider(request: Request) -> EmbeddingProvider:
    return request.app.state.embedding_provider


def get_tool_registry(request: Request) -> ToolRegistry:
    return request.app.state.tool_registry


def get_tool_executor(request: Request) -> ToolExecutor:
    return request.app.state.tool_executor


def get_vector_repository(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> VectorRetrievalRepository:
    override: VectorRetrievalRepository | None = getattr(
        request.app.state, "vector_repository", None
    )
    if override is not None:
        return override
    return PgVectorRetrievalRepository(session)


def get_auth_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AuthService:
    return AuthService(session=session, settings=settings)


def _is_trusted_proxy(ip_str: str, trusted: list) -> bool:
    """Return True if ip_str matches any trusted proxy entry (literal IP or CIDR)."""
    try:
        ip = ip_address(ip_str)
    except ValueError:
        return False
    for entry in trusted:
        if ip == entry:
            return True
        try:
            if ip in entry:  # entry is an ip_network; ip_address.__contains__ supports this
                return True
        except TypeError:
            pass  # entry is an ip_address; already compared above
    return False


def _client_ip(request: Request, settings: Settings) -> str:
    """Resolve the client IP, honoring trusted proxies only.

    Never trusts arbitrary client-supplied forwarding headers. X-Forwarded-For
    is used only when the direct connection IP is a configured trusted proxy.

    The proxy chain is walked right-to-left (from the IP the immediate trusted
    proxy observed back toward the client): the rightmost untrusted entry is the
    client IP. Consuming the leftmost entry would let a spoofing client behind a
    trusted proxy forge its rate-limit identity.
    """
    direct = request.client.host if request.client else ""
    trusted = [
        (ip_network(entry.strip(), strict=False) if "/" in entry else ip_address(entry.strip()))
        for entry in settings.trusted_proxy_ips
    ]

    if not _is_trusted_proxy(direct, trusted):
        return direct

    forwarded = request.headers.get("x-forwarded-for", "")
    if not forwarded:
        return direct

    entries = [e.strip() for e in forwarded.split(",") if e.strip()]
    client = direct
    for entry in reversed(entries):
        if _is_trusted_proxy(entry, trusted):
            # This entry is a trusted proxy; keep walking left.
            continue
        # First untrusted entry from the right is the client IP.
        client = entry
        break
    return client


def get_rate_limiter(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> FixedWindowRateLimiter:
    """Return the application's shared auth rate limiter (per app instance).

    Stored on ``app.state`` so each app instance gets its own limiter; this keeps
    test isolation intact since tests create a fresh app per test. Suitable for
    the single-process uvicorn topology documented in docker-compose.yml.
    """
    limiter = getattr(request.app.state, "auth_rate_limiter", None)
    if limiter is None:
        limiter = FixedWindowRateLimiter(
            max_attempts=settings.auth_rate_limit_max_attempts,
            window_seconds=settings.auth_rate_limit_window_seconds,
        )
        request.app.state.auth_rate_limiter = limiter
    return limiter


async def enforce_auth_rate_limit(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    limiter: Annotated[FixedWindowRateLimiter, Depends(get_rate_limiter)],
) -> None:
    """Enforce per-IP and per-email auth rate limits.

    Applied to /auth/login and /auth/register. Returns 429 with Retry-After on
    breach. The identifier used for the per-email limit is only recorded after
    the request body has been parsed by the route handler; this dependency
    enforces the per-IP limit, while routes enforce per-email separately.
    """
    ip = _client_ip(request, settings)
    try:
        limiter.record_attempt(scope="auth:ip", identifier=ip)
    except RateLimitExceeded as exc:
        raise AppError(
            "Too many requests. Try again later.",
            code="rate_limited",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc


def get_agent_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AgentService:
    return AgentService(session=session)


def get_tool_binding_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_service: Annotated[AgentService, Depends(get_agent_service)],
    tool_registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
) -> ToolBindingService:
    return ToolBindingService(
        session=session,
        agent_service=agent_service,
        registry=tool_registry,
    )


def get_retrieval_service(
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    repository: Annotated[VectorRetrievalRepository, Depends(get_vector_repository)],
) -> KnowledgeRetrievalService:
    return KnowledgeRetrievalService(
        embedding_provider=embedding_provider,
        repository=repository,
    )


def get_knowledge_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_service: Annotated[AgentService, Depends(get_agent_service)],
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
    retrieval_service: Annotated[KnowledgeRetrievalService, Depends(get_retrieval_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> KnowledgeService:
    ingestion_pipeline = DocumentIngestionPipeline(
        session=session,
        embedding_provider=embedding_provider,
        config=IngestionConfig(
            max_file_bytes=settings.knowledge_max_file_bytes,
            max_extracted_chars=settings.knowledge_max_extracted_chars,
            chunk_size_chars=settings.knowledge_chunk_size_chars,
            chunk_overlap_chars=settings.knowledge_chunk_overlap_chars,
            max_chunks_per_document=settings.knowledge_max_chunks_per_document,
            embedding_batch_size=settings.embedding_batch_size,
        ),
    )
    return KnowledgeService(
        session=session,
        agent_service=agent_service,
        ingestion_pipeline=ingestion_pipeline,
        retrieval_service=retrieval_service,
    )


def get_memory_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_service: Annotated[AgentService, Depends(get_agent_service)],
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
) -> MemoryService:
    return MemoryService(
        session=session,
        agent_service=agent_service,
        embedding_provider=embedding_provider,
    )


def get_execution_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_service: Annotated[AgentService, Depends(get_agent_service)],
    providers: Annotated[dict[str, ModelProvider], Depends(get_providers)],
    tool_binding_service: Annotated[ToolBindingService, Depends(get_tool_binding_service)],
    tool_registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
    tool_executor: Annotated[ToolExecutor, Depends(get_tool_executor)],
    knowledge_service: Annotated[KnowledgeService, Depends(get_knowledge_service)],
    retrieval_service: Annotated[KnowledgeRetrievalService, Depends(get_retrieval_service)],
    memory_service: Annotated[MemoryService, Depends(get_memory_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AgentExecutionService:
    limits = ExecutionLimits(
        max_rounds=settings.tool_max_rounds,
        max_calls_per_execution=settings.tool_max_calls_per_execution,
        max_context_bytes=settings.tool_max_context_bytes,
        knowledge_top_k=settings.knowledge_default_top_k,
        knowledge_similarity_threshold=settings.knowledge_default_similarity_threshold,
        knowledge_max_context_bytes=settings.knowledge_max_context_bytes,
        memory_top_k=settings.memory_default_top_k,
        memory_max_context_bytes=settings.memory_max_context_bytes,
    )
    return AgentExecutionService(
        session=session,
        agent_service=agent_service,
        providers=providers,
        tool_binding_service=tool_binding_service,
        tool_registry=tool_registry,
        tool_executor=tool_executor,
        knowledge_service=knowledge_service,
        retrieval_service=retrieval_service,
        memory_service=memory_service,
        limits=limits,
    )


def get_workflow_validator(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> WorkflowValidationService:
    return WorkflowValidationService(
        WorkflowValidationLimits(
            max_nodes=settings.workflow_max_nodes,
            max_edges=settings.workflow_max_edges,
        )
    )


def get_workflow_definition_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    validator: Annotated[WorkflowValidationService, Depends(get_workflow_validator)],
) -> WorkflowDefinitionService:
    return WorkflowDefinitionService(session=session, validator=validator)


def get_workflow_execution_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    definition_service: Annotated[
        WorkflowDefinitionService, Depends(get_workflow_definition_service)
    ],
    validator: Annotated[WorkflowValidationService, Depends(get_workflow_validator)],
    agent_execution_service: Annotated[AgentExecutionService, Depends(get_execution_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> WorkflowExecutionService:
    db_manager: DatabaseManager = request.app.state.db
    checkpointer = AsyncSQLAlchemyCheckpointSaver(db_manager.session_factory)
    retry_policy = RetryPolicyConfig(
        lease_duration_seconds=settings.worker_lease_duration_seconds,
        max_attempts=settings.worker_max_attempts,
        retry_base_seconds=settings.worker_retry_base_seconds,
        retry_max_seconds=settings.worker_retry_max_seconds,
    )
    return WorkflowExecutionService(
        session=session,
        definition_service=definition_service,
        validator=validator,
        agent_execution_service=agent_execution_service,
        checkpointer=checkpointer,
        retry_policy=retry_policy,
        limits=WorkflowRunLimits(
            max_agent_steps=settings.workflow_max_agent_steps,
            max_duration_seconds=settings.workflow_max_duration_seconds,
            max_input_bytes=settings.workflow_max_input_bytes,
            max_state_bytes=settings.workflow_max_state_bytes,
            recursion_limit=settings.workflow_recursion_limit,
            max_attempts=settings.worker_max_attempts,
        ),
    )


def get_approval_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ApprovalService:
    retry_policy = RetryPolicyConfig(
        lease_duration_seconds=settings.worker_lease_duration_seconds,
        max_attempts=settings.worker_max_attempts,
        retry_base_seconds=settings.worker_retry_base_seconds,
        retry_max_seconds=settings.worker_retry_max_seconds,
    )
    return ApprovalService(session=session, retry_policy=retry_policy)


def get_operations_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> OperationsService:
    db_manager: DatabaseManager = request.app.state.db
    metrics: MetricsRegistry = getattr(request.app.state, "metrics", None) or MetricsRegistry()
    return OperationsService(
        session=session,
        db_manager=db_manager,
        metrics=metrics,
        stale_after_seconds=settings.worker_stale_after_seconds,
    )


def get_evaluator_registry() -> EvaluatorRegistry:
    return create_default_evaluator_registry()


def get_evaluation_dataset_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> EvaluationDatasetService:
    return EvaluationDatasetService(session=session)


def get_evaluation_suite_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> EvaluationSuiteService:
    return EvaluationSuiteService(session=session)


def get_evaluation_run_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_service: Annotated[AgentService, Depends(get_agent_service)],
    tool_binding_service: Annotated[ToolBindingService, Depends(get_tool_binding_service)],
    tool_registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
    dataset_service: Annotated[EvaluationDatasetService, Depends(get_evaluation_dataset_service)],
    suite_service: Annotated[EvaluationSuiteService, Depends(get_evaluation_suite_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> EvaluationRunService:
    retry_policy = RetryPolicyConfig(
        lease_duration_seconds=settings.worker_lease_duration_seconds,
        max_attempts=settings.worker_max_attempts,
        retry_base_seconds=settings.worker_retry_base_seconds,
        retry_max_seconds=settings.worker_retry_max_seconds,
    )
    limits = EvaluationRunLimits(
        max_cases_per_run=settings.eval_max_cases_per_run,
        case_concurrency=settings.eval_case_concurrency,
        case_timeout_seconds=settings.eval_case_timeout_seconds,
        run_timeout_seconds=settings.eval_run_timeout_seconds,
        judge_max_retries=settings.eval_judge_max_retries,
        max_input_bytes=settings.eval_max_input_bytes,
        max_output_bytes=settings.eval_max_output_bytes,
    )
    return EvaluationRunService(
        session=session,
        agent_service=agent_service,
        tool_binding_service=tool_binding_service,
        tool_registry=tool_registry,
        dataset_service=dataset_service,
        suite_service=suite_service,
        retry_policy=retry_policy,
        limits=limits,
    )


def is_admin_user(user: User, settings: Settings) -> bool:
    """Explicit fail-closed check: DB is_admin flag only.

    AGENTFLOW_ADMIN_EMAILS is deprecated (M-07): granting admin via an env
    var bypasses audit-logged bootstrap provisioning. Only the DB
    ``is_admin`` flag is honored.
    """
    return bool(getattr(user, "is_admin", False))


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(
            "Authentication required",
            code="authentication_required",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await auth_service.get_authenticated_user(credentials.credentials)


AppSettingsDep = Annotated[Settings, Depends(get_app_settings)]
DbSession = Annotated[AsyncSession, Depends(get_db_session)]
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
AgentServiceDep = Annotated[AgentService, Depends(get_agent_service)]
ToolRegistryDep = Annotated[ToolRegistry, Depends(get_tool_registry)]
ToolBindingServiceDep = Annotated[ToolBindingService, Depends(get_tool_binding_service)]
KnowledgeServiceDep = Annotated[KnowledgeService, Depends(get_knowledge_service)]
MemoryServiceDep = Annotated[MemoryService, Depends(get_memory_service)]
EmbeddingProviderDep = Annotated[EmbeddingProvider, Depends(get_embedding_provider)]
ExecutionServiceDep = Annotated[AgentExecutionService, Depends(get_execution_service)]
WorkflowDefinitionServiceDep = Annotated[
    WorkflowDefinitionService, Depends(get_workflow_definition_service)
]
WorkflowExecutionServiceDep = Annotated[
    WorkflowExecutionService, Depends(get_workflow_execution_service)
]
ApprovalServiceDep = Annotated[ApprovalService, Depends(get_approval_service)]
OperationsServiceDep = Annotated[OperationsService, Depends(get_operations_service)]
EvaluatorRegistryDep = Annotated[EvaluatorRegistry, Depends(get_evaluator_registry)]
EvaluationDatasetServiceDep = Annotated[
    EvaluationDatasetService, Depends(get_evaluation_dataset_service)
]
EvaluationSuiteServiceDep = Annotated[EvaluationSuiteService, Depends(get_evaluation_suite_service)]
EvaluationRunServiceDep = Annotated[EvaluationRunService, Depends(get_evaluation_run_service)]
OllamaProviderDep = Annotated[ModelProvider, Depends(get_ollama_provider)]
CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_admin_user(
    current_user: CurrentUser,
    settings: AppSettingsDep,
) -> User:
    if not is_admin_user(current_user, settings):
        raise AppError(
            "Administrator privileges are required.",
            code="admin_required",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return current_user


CurrentAdminUser = Annotated[User, Depends(require_admin_user)]
