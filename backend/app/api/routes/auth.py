"""Authentication API routes."""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.deps import AuthServiceDep, CurrentUser
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserResponse

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
async def register(payload: RegisterRequest, auth_service: AuthServiceDep) -> UserResponse:
    """Create a new user account and return its public profile."""
    user = await auth_service.register_user(email=payload.email, password=payload.password)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate and obtain a JWT access token",
)
async def login(payload: LoginRequest, auth_service: AuthServiceDep) -> TokenResponse:
    """Validate credentials and return a signed bearer access token."""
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
