"""Authentication API routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import (
    AppSettingsDep,
    AuthServiceDep,
    CurrentUser,
    enforce_auth_rate_limit,
    get_rate_limiter,
)
from app.core.errors import AppError
from app.core.rate_limit import FixedWindowRateLimiter, RateLimitExceeded
from app.core.security import TokenValidationError, decode_access_token
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserResponse

_bearer_scheme = HTTPBearer(auto_error=False)
_BEARER_HEADERS = {"WWW-Authenticate": "Bearer"}

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
    dependencies=[Depends(enforce_auth_rate_limit)],
)
async def register(
    payload: RegisterRequest,
    auth_service: AuthServiceDep,
    limiter: Annotated[FixedWindowRateLimiter, Depends(get_rate_limiter)],
) -> UserResponse:
    """Create a new user account and return its public profile."""
    # Per-email limit (after body parse; counts even for unknown emails to avoid
    # enumeration via rate-limit differences).
    try:
        limiter.record_attempt(scope="auth:email", identifier=payload.email)
    except RateLimitExceeded as exc:
        raise AppError(
            "Too many requests. Try again later.",
            code="rate_limited",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc

    user = await auth_service.register_user(email=payload.email, password=payload.password)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate and obtain a JWT access token",
    dependencies=[Depends(enforce_auth_rate_limit)],
)
async def login(
    payload: LoginRequest,
    auth_service: AuthServiceDep,
    limiter: Annotated[FixedWindowRateLimiter, Depends(get_rate_limiter)],
) -> TokenResponse:
    """Validate credentials and return a signed bearer access token."""
    try:
        limiter.record_attempt(scope="auth:email", identifier=payload.email)
    except RateLimitExceeded as exc:
        raise AppError(
            "Too many requests. Try again later.",
            code="rate_limited",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc

    issued = await auth_service.authenticate_user(email=payload.email, password=payload.password)
    return TokenResponse(
        access_token=issued.access_token,
        token_type=issued.token_type,
        expires_in=issued.expires_in,
    )


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Get the authenticated user profile",
)
async def read_me(current_user: CurrentUser) -> UserResponse:
    """Return the public profile of the currently authenticated user."""
    return UserResponse.model_validate(current_user)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the current access token and end the session",
)
async def logout(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    auth_service: AuthServiceDep,
    settings: AppSettingsDep,
) -> None:
    """Revoke the current JWT so it can no longer be used for authenticated requests.

    The token's jti is recorded in the revocation store until its natural expiry,
    so clearing the browser cookie is not the only invalidation mechanism.
    Fails closed: if the token cannot be decoded or the revocation store is
    unavailable, the request is rejected with 401.
    """
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(
            "Authentication required",
            code="authentication_required",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials, settings)
    except TokenValidationError as exc:
        raise AppError(
            "Could not validate credentials",
            code="authentication_failed",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers=_BEARER_HEADERS,
        ) from exc
    await auth_service.revoke_token(token_id=payload.token_id, user_id=payload.subject)
