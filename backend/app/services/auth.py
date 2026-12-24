"""Authentication and user account service layer."""

from __future__ import annotations

from uuid import UUID

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import (
    IssuedToken,
    TokenValidationError,
    create_access_token,
    decode_access_token,
    hash_password,
    password_needs_rehash,
    verify_dummy_password,
    verify_password,
)
from app.models.user import User

_BEARER_HEADERS = {"WWW-Authenticate": "Bearer"}


def _invalid_credentials_error() -> AppError:
    return AppError(
        "Invalid email or password",
        code="invalid_credentials",
        status_code=status.HTTP_401_UNAUTHORIZED,
        headers=_BEARER_HEADERS,
    )


def _authentication_required_error(message: str = "Could not validate credentials") -> AppError:
    return AppError(
        message,
        code="authentication_failed",
        status_code=status.HTTP_401_UNAUTHORIZED,
        headers=_BEARER_HEADERS,
    )


class AuthService:
    """Encapsulates user registration, credential authentication, and token resolution."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    async def get_user_by_email(self, email: str) -> User | None:
        normalized_email = email.strip().lower()
        result = await self._session.execute(select(User).where(User.email == normalized_email))
        return result.scalar_one_or_none()

    async def get_user_by_id(self, user_id: UUID) -> User | None:
        result = await self._session.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def register_user(self, *, email: str, password: str) -> User:
        """Create a new active user with an Argon2id-hashed password."""
        normalized_email = email.strip().lower()
        existing = await self.get_user_by_email(normalized_email)
        if existing is not None:
            raise AppError(
                "An account with this email already exists",
                code="email_already_registered",
                status_code=status.HTTP_409_CONFLICT,
            )

        user = User(
            email=normalized_email,
            hashed_password=hash_password(password),
            is_active=True,
        )
        self._session.add(user)
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise AppError(
                "An account with this email already exists",
                code="email_already_registered",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        await self._session.refresh(user)
        return user

    async def authenticate_user(self, *, email: str, password: str) -> IssuedToken:
        """Verify credentials and issue a signed JWT access token.

        Always returns a generic failure error without revealing whether an email exists.
        """
        normalized_email = email.strip().lower()
        user = await self.get_user_by_email(normalized_email)

        if user is None:
            verify_dummy_password(password)
            raise _invalid_credentials_error()

        if not verify_password(password, user.hashed_password):
            raise _invalid_credentials_error()

        if not user.is_active:
            raise _invalid_credentials_error()

        if password_needs_rehash(user.hashed_password):
            user.hashed_password = hash_password(password)
            await self._session.commit()

        return create_access_token(user.id, self._settings)

    async def get_authenticated_user(self, token: str) -> User:
        """Decode and validate an access token, then load the corresponding active user."""
        try:
            payload = decode_access_token(token, self._settings)
        except TokenValidationError as exc:
            raise _authentication_required_error(str(exc)) from exc

        user = await self.get_user_by_id(payload.subject)
        if user is None or not user.is_active:
            raise _authentication_required_error()

        return user
