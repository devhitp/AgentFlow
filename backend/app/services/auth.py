"""Authentication and user account service layer."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import status
from sqlalchemy import delete, func, select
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
from app.models.revoked_token import RevokedToken
from app.models.user import User

_BEARER_HEADERS = {"WWW-Authenticate": "Bearer"}


def _invalid_credentials_error() -> AppError:
    return AppError(
        "Invalid email or password",
        code="invalid_credentials",
        status_code=status.HTTP_401_UNAUTHORIZED,
        headers=_BEARER_HEADERS,
    )


def _registration_disabled_error() -> AppError:
    return AppError(
        "Public registration is disabled",
        code="registration_disabled",
        status_code=status.HTTP_403_FORBIDDEN,
    )


def _weak_password_error() -> AppError:
    return AppError(
        "Password does not meet complexity requirements.",
        code="weak_password",
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )


_PASSWORD_COMPLEXITY_RE = re.compile(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,128}$")


def _is_password_strong(password: str) -> bool:
    """Return True if the password meets the complexity policy (L-01).

    Requires at least 8 characters, one lowercase, one uppercase, one digit, and
    one non-alphanumeric character.
    """
    return bool(_PASSWORD_COMPLEXITY_RE.match(password or ""))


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
        if not self._settings.allow_registration:
            raise _registration_disabled_error()

        if not _is_password_strong(password):
            raise _weak_password_error()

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
        """Decode and validate an access token, then load the corresponding active user.

        Fails closed on revocation: if the token's jti is recorded in the
        revocation store the request is rejected, and any revocation-store
        error also rejects the request rather than granting access.
        """
        try:
            payload = decode_access_token(token, self._settings)
        except TokenValidationError as exc:
            raise _authentication_required_error(str(exc)) from exc

        try:
            is_revoked = await self._is_token_revoked(
                token_id=payload.token_id,
                user_id=payload.subject,
                issued_at=payload.issued_at,
            )
        except Exception as exc:
            # Revocation store unavailable: fail closed, never grant access.
            raise _authentication_required_error("revocation store unavailable") from exc
        if is_revoked:
            raise _authentication_required_error("token revoked")

        user = await self.get_user_by_id(payload.subject)
        if user is None or not user.is_active:
            raise _authentication_required_error()

        return user

    async def _is_token_revoked(
        self, *, token_id: str, user_id: UUID, issued_at: datetime | None = None
    ) -> bool:
        """Return True if the token jti is revoked and not yet expired.

        A sentinel row with jti=None revokes only tokens issued before the
        sentinel's creation time, so re-login after revocation still works.
        """
        now = datetime.now(UTC)
        # Sentinel check: any per-user revocation marker issued after this token.
        sentinel_result = await self._session.execute(
            select(func.count())
            .select_from(RevokedToken)
            .where(
                RevokedToken.jti.is_(None),
                RevokedToken.user_id == user_id,
                RevokedToken.expires_at > now,
                RevokedToken.created_at > (issued_at or datetime.min.replace(tzinfo=UTC)),
            )
        )
        if int(sentinel_result.scalar_one()) > 0:
            return True
        # Per-token jti check.
        result = await self._session.execute(
            select(func.count())
            .select_from(RevokedToken)
            .where(
                RevokedToken.jti == token_id,
                RevokedToken.user_id == user_id,
                RevokedToken.expires_at > now,
            )
        )
        return int(result.scalar_one()) > 0

    async def revoke_token(self, *, token_id: str, user_id: UUID) -> None:
        """Record a token jti as revoked until its natural expiry."""
        from sqlalchemy.exc import IntegrityError

        try:
            self._session.add(
                RevokedToken(
                    jti=token_id,
                    user_id=user_id,
                    expires_at=datetime.now(UTC)
                    + timedelta(minutes=self._settings.access_token_expire_minutes),
                )
            )
            await self._session.commit()
        except IntegrityError:
            await self._session.rollback()

    async def revoke_all_user_tokens(self, *, user_id: UUID) -> None:
        """Revoke all tokens for a user (password change, deactivation, etc.).

        Records a sentinel revocation entry (jti=None) for the user. The
        revocation check treats any sentinel row not yet expired as revoking
        every token for that user. Existing per-token rows are cleared first
        to avoid duplicate sentinel accumulation.
        """
        await self._session.execute(delete(RevokedToken).where(RevokedToken.user_id == user_id))
        self._session.add(
            RevokedToken(
                jti=None,
                user_id=user_id,
                expires_at=datetime.now(UTC)
                + timedelta(minutes=self._settings.access_token_expire_minutes),
            )
        )
        await self._session.commit()

    async def cleanup_expired_revocations(self) -> int:
        """Remove revocation entries whose natural expiry has passed. Returns count removed."""
        now = datetime.now(UTC)
        result = await self._session.execute(
            delete(RevokedToken).where(RevokedToken.expires_at <= now)
        )
        await self._session.commit()
        return int(result.rowcount or 0)
