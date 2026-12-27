"""Password hashing (Argon2id) and JWT access token utilities."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from jwt import ExpiredSignatureError, InvalidTokenError

from app.core.config import Settings

TokenType = Literal["access"]

# OWASP-aligned Argon2id parameters.
_PASSWORD_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

# Pre-computed dummy hash used to equalize work when a login email does not exist.
_DUMMY_PASSWORD_HASH = _PASSWORD_HASHER.hash("agentflow-timing-equalizer-placeholder")

_REQUIRED_ACCESS_CLAIMS = ["sub", "exp", "iat", "jti", "type", "iss", "aud"]


class TokenValidationError(Exception):
    """Raised when a JWT cannot be decoded or fails claim validation."""


@dataclass(frozen=True, slots=True)
class TokenPayload:
    """Validated claims extracted from an access token."""

    subject: UUID
    token_id: str
    token_type: TokenType
    issued_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class IssuedToken:
    """Signed access token and associated client metadata."""

    access_token: str
    token_type: Literal["bearer"]
    expires_in: int


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _PASSWORD_HASHER.verify(hashed_password, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Run Argon2 verification against a dummy hash to mitigate user enumeration timing leaks."""
    verify_password(plain_password, _DUMMY_PASSWORD_HASH)


def password_needs_rehash(hashed_password: str) -> bool:
    """Return True if a stored hash should be upgraded to the current Argon2id parameters."""
    return _PASSWORD_HASHER.check_needs_rehash(hashed_password)


def create_access_token(
    subject: UUID | str,
    settings: Settings,
    *,
    expires_delta: timedelta | None = None,
) -> IssuedToken:
    """Create a signed JWT access token with required standard and type claims."""
    now = datetime.now(UTC)
    lifetime = expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    expires_at = now + lifetime

    payload = {
        "sub": str(subject),
        "jti": str(uuid4()),
        "type": "access",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    return IssuedToken(
        access_token=encoded,
        token_type="bearer",
        expires_in=max(0, int(lifetime.total_seconds())),
    )


def decode_access_token(token: str, settings: Settings) -> TokenPayload:
    """Validate signature, expiration, issuer, type, and required claims of an access token."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": _REQUIRED_ACCESS_CLAIMS},
        )
    except ExpiredSignatureError as exc:
        raise TokenValidationError("Token has expired") from exc
    except InvalidTokenError as exc:
        raise TokenValidationError("Invalid token") from exc

    if claims.get("type") != "access":
        raise TokenValidationError("Invalid token type")

    try:
        subject = UUID(str(claims["sub"]))
    except (ValueError, TypeError) as exc:
        raise TokenValidationError("Invalid token subject") from exc

    token_id = claims.get("jti")
    if not isinstance(token_id, str) or not token_id:
        raise TokenValidationError("Invalid token identifier")

    return TokenPayload(
        subject=subject,
        token_id=token_id,
        token_type="access",
        issued_at=datetime.fromtimestamp(int(claims["iat"]), tz=UTC),
        expires_at=datetime.fromtimestamp(int(claims["exp"]), tz=UTC),
    )
