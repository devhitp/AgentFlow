"""Reusable FastAPI dependencies for configuration, database sessions, and authentication."""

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
from app.services.agent import AgentService
from app.services.auth import AuthService

_bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    """Return active Settings stored on the FastAPI app state."""
    return request.app.state.settings


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a managed async database session tied to the application's DatabaseManager."""
    db_manager: DatabaseManager = request.app.state.db
    async for session in db_manager.session():
        yield session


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
CurrentUser = Annotated[User, Depends(get_current_user)]
