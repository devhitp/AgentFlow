"""Reusable FastAPI dependencies for DB sessions, providers, tools, workflows, and auth."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import DatabaseManager
from app.models.user import User
from app.providers.base import ModelProvider
from app.services.agent import AgentService
from app.services.auth import AuthService
from app.services.execution import AgentExecutionService, ExecutionLimits
from app.services.tools import ToolBindingService
from app.services.workflow_definition import WorkflowDefinitionService
from app.services.workflow_execution import WorkflowExecutionService, WorkflowRunLimits
from app.tools.executor import ToolExecutor
from app.tools.registry import ToolRegistry
from app.workflows.validation import WorkflowValidationLimits, WorkflowValidationService

_bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    """Return active Settings stored on the FastAPI app state."""
    return request.app.state.settings


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a managed async database session tied to the application's DatabaseManager."""
    db_manager: DatabaseManager = request.app.state.db
    async for session in db_manager.session():
        yield session


def get_providers(request: Request) -> dict[str, ModelProvider]:
    """Return registered model providers stored on the FastAPI app state."""
    return request.app.state.providers


def get_ollama_provider(
    providers: Annotated[dict[str, ModelProvider], Depends(get_providers)],
) -> ModelProvider:
    """Return the configured Ollama ModelProvider instance."""
    return providers["ollama"]


def get_tool_registry(request: Request) -> ToolRegistry:
    """Return the explicit tool registry stored on the FastAPI app state."""
    return request.app.state.tool_registry


def get_tool_executor(request: Request) -> ToolExecutor:
    """Return the bounded ToolExecutor stored on the FastAPI app state."""
    return request.app.state.tool_executor


def get_auth_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AuthService:
    """Construct an AuthService bound to the current request's DB session and settings."""
    return AuthService(session=session, settings=settings)


def get_agent_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AgentService:
    """Construct an AgentService bound to the current request's DB session."""
    return AgentService(session=session)


def get_tool_binding_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_service: Annotated[AgentService, Depends(get_agent_service)],
    tool_registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
) -> ToolBindingService:
    """Construct a ToolBindingService scoped to the current request."""
    return ToolBindingService(
        session=session,
        agent_service=agent_service,
        registry=tool_registry,
    )


def get_execution_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_service: Annotated[AgentService, Depends(get_agent_service)],
    providers: Annotated[dict[str, ModelProvider], Depends(get_providers)],
    tool_binding_service: Annotated[ToolBindingService, Depends(get_tool_binding_service)],
    tool_registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
    tool_executor: Annotated[ToolExecutor, Depends(get_tool_executor)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AgentExecutionService:
    """Construct an AgentExecutionService bound to the current session, tools, and providers."""
    limits = ExecutionLimits(
        max_rounds=settings.tool_max_rounds,
        max_calls_per_execution=settings.tool_max_calls_per_execution,
        max_context_bytes=settings.tool_max_context_bytes,
    )
    return AgentExecutionService(
        session=session,
        agent_service=agent_service,
        providers=providers,
        tool_binding_service=tool_binding_service,
        tool_registry=tool_registry,
        tool_executor=tool_executor,
        limits=limits,
    )


def get_workflow_validator(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> WorkflowValidationService:
    """Construct a WorkflowValidationService configured from Settings."""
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
    """Construct a WorkflowDefinitionService bound to the current request."""
    return WorkflowDefinitionService(session=session, validator=validator)


def get_workflow_execution_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    definition_service: Annotated[
        WorkflowDefinitionService, Depends(get_workflow_definition_service)
    ],
    validator: Annotated[WorkflowValidationService, Depends(get_workflow_validator)],
    agent_execution_service: Annotated[AgentExecutionService, Depends(get_execution_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> WorkflowExecutionService:
    """Construct a WorkflowExecutionService backed by LangGraph and AgentExecutionService."""
    return WorkflowExecutionService(
        session=session,
        definition_service=definition_service,
        validator=validator,
        agent_execution_service=agent_execution_service,
        limits=WorkflowRunLimits(
            max_agent_steps=settings.workflow_max_agent_steps,
            max_duration_seconds=settings.workflow_max_duration_seconds,
            max_input_bytes=settings.workflow_max_input_bytes,
            max_state_bytes=settings.workflow_max_state_bytes,
            recursion_limit=settings.workflow_recursion_limit,
        ),
    )


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> User:
    """Authenticate the caller via a Bearer JWT access token and return the active User."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(
            "Authentication required",
            code="authentication_required",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await auth_service.get_authenticated_user(credentials.credentials)


DbSession = Annotated[AsyncSession, Depends(get_db_session)]
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
AgentServiceDep = Annotated[AgentService, Depends(get_agent_service)]
ToolRegistryDep = Annotated[ToolRegistry, Depends(get_tool_registry)]
ToolBindingServiceDep = Annotated[ToolBindingService, Depends(get_tool_binding_service)]
ExecutionServiceDep = Annotated[AgentExecutionService, Depends(get_execution_service)]
WorkflowDefinitionServiceDep = Annotated[
    WorkflowDefinitionService, Depends(get_workflow_definition_service)
]
WorkflowExecutionServiceDep = Annotated[
    WorkflowExecutionService, Depends(get_workflow_execution_service)
]
OllamaProviderDep = Annotated[ModelProvider, Depends(get_ollama_provider)]
CurrentUser = Annotated[User, Depends(get_current_user)]
