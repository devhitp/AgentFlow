"""Comprehensive authentication endpoint and JWT security tests."""

from __future__ import annotations

from datetime import timedelta

import jwt
from httpx2 import AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.db.session import DatabaseManager
from app.models import User


async def test_register_creates_user_with_hashed_password_and_safe_response(
    async_client: AsyncClient,
    db_manager: DatabaseManager,
) -> None:
    raw_password = "SecurePassword123!"
    response = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "  Alice@Example.com  ", "password": raw_password},
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["email"] == "alice@example.com"
    assert payload["is_active"] is True
    assert "id" in payload
    assert "created_at" in payload
    assert "updated_at" in payload
    assert "hashed_password" not in payload
    assert "password" not in payload
    assert raw_password not in response.text

    async for session in db_manager.session():
        result = await session.execute(select(User).where(User.email == "alice@example.com"))
        stored_user = result.scalar_one()
        assert stored_user.hashed_password != raw_password
        assert stored_user.hashed_password.startswith("$argon2id$")


async def test_register_rejects_duplicate_email(async_client: AsyncClient) -> None:
    first = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "bob@example.com", "password": "SecurePassword123!"},
    )
    assert first.status_code == 201

    duplicate = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "BOB@example.com", "password": "DifferentPassword123!"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "email_already_registered"


async def test_register_validation_redacts_password_in_error_details(
    async_client: AsyncClient,
) -> None:
    short_password = "pw123"
    response = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "bad@example.com", "password": short_password},
    )

    assert response.status_code == 422
    assert short_password not in response.text
    assert response.json()["error"]["details"][0]["input"] == "[REDACTED]"


async def test_register_rejects_weak_password(async_client: AsyncClient) -> None:
    # 12 chars but all lowercase — fails complexity (no digit/upper/symbol).
    response = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "weak@example.com", "password": "alllowercase"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "weak_password"


async def test_register_rejects_password_without_character_class(async_client: AsyncClient) -> None:
    # No digit, no uppercase, no symbol — all missing.
    response = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "lowercase@example.com", "password": "alllowercase"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "weak_password"


async def test_register_accepts_strong_password(async_client: AsyncClient) -> None:
    response = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "strong@example.com", "password": "Str0ng!Pass"},
    )
    assert response.status_code == 201, response.text


async def test_jwt_access_token_includes_aud_claim(
    async_client: AsyncClient,
    db_manager: DatabaseManager,
) -> None:
    await async_client.post(
        "/api/v1/auth/register",
        json={"email": "aud@example.com", "password": "Str0ng!Pass"},
    )
    login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "aud@example.com", "password": "Str0ng!Pass"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    import jwt

    claims = jwt.decode(
        token,
        options={"verify_signature": False},
    )
    assert claims["aud"] == "agentflow-api"


async def test_jwt_with_wrong_audience_is_rejected(
    async_client: AsyncClient,
    db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "aud2@example.com", "password": "Str0ng!Pass2"},
    )
    user_id = reg.json()["id"]
    login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "aud2@example.com", "password": "Str0ng!Pass2"},
    )
    assert login.status_code == 200

    # Sign a token with the correct secret but a different audience; decode
    # must reject it on aud mismatch (not just signature).
    import jwt

    tampered = jwt.encode(
        {
            "sub": user_id,
            "jti": "wrong-aud-jti",
            "type": "access",
            "iss": test_settings.jwt_issuer,
            "aud": "other-audience",
            "iat": 1700000000,
            "exp": 9999999999,
        },
        test_settings.jwt_secret_key.get_secret_value(),
        algorithm=test_settings.jwt_algorithm,
    )
    response = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tampered}"},
    )
    assert response.status_code == 401


async def test_login_returns_jwt_access_token_and_metadata(
    async_client: AsyncClient,
    test_settings: Settings,
) -> None:
    await async_client.post(
        "/api/v1/auth/register",
        json={"email": "carol@example.com", "password": "SecurePassword123!"},
    )

    response = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "carol@example.com", "password": "SecurePassword123!"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["token_type"] == "bearer"
    assert payload["expires_in"] == test_settings.access_token_expire_minutes * 60
    assert isinstance(payload["access_token"], str)
    assert "hashed_password" not in payload


async def test_login_wrong_password_and_unknown_email_return_identical_generic_error(
    async_client: AsyncClient,
) -> None:
    await async_client.post(
        "/api/v1/auth/register",
        json={"email": "dave@example.com", "password": "CorrectPassword123!"},
    )

    wrong_pw = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "dave@example.com", "password": "WrongPassword123!"},
    )
    unknown_email = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "nonexistent@example.com", "password": "WrongPassword123!"},
    )

    assert wrong_pw.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_pw.headers.get("www-authenticate") == "Bearer"
    assert unknown_email.headers.get("www-authenticate") == "Bearer"
    assert wrong_pw.json() == unknown_email.json()
    assert wrong_pw.json() == {
        "error": {
            "code": "invalid_credentials",
            "message": "Invalid email or password",
        }
    }


async def test_login_rejects_inactive_user_with_generic_error(
    async_client: AsyncClient,
    db_manager: DatabaseManager,
) -> None:
    async for session in db_manager.session():
        session.add(
            User(
                email="inactive@example.com",
                hashed_password=hash_password("SecurePassword123!"),
                is_active=False,
            )
        )
        await session.commit()

    response = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@example.com", "password": "SecurePassword123!"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


async def test_me_returns_authenticated_user_profile(async_client: AsyncClient) -> None:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "eve@example.com", "password": "SecurePassword123!"},
    )
    login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "eve@example.com", "password": "SecurePassword123!"},
    )
    token = login.json()["access_token"]

    me = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert me.status_code == 200
    payload = me.json()
    assert payload["id"] == reg.json()["id"]
    assert payload["email"] == "eve@example.com"
    assert payload["is_active"] is True
    assert "hashed_password" not in payload
    assert "password" not in payload


async def test_me_rejects_missing_invalid_expired_and_wrong_type_tokens(
    async_client: AsyncClient,
    test_settings: Settings,
) -> None:
    reg = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "frank@example.com", "password": "SecurePassword123!"},
    )
    user_id = reg.json()["id"]

    # Missing token
    missing = await async_client.get("/api/v1/auth/me")
    assert missing.status_code == 401
    assert missing.headers.get("www-authenticate") == "Bearer"

    # Invalid token string
    invalid = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-valid-jwt"},
    )
    assert invalid.status_code == 401
    assert invalid.headers.get("www-authenticate") == "Bearer"

    # Expired token
    expired_token = create_access_token(
        user_id,
        test_settings,
        expires_delta=timedelta(seconds=-10),
    )
    expired = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token.access_token}"},
    )
    assert expired.status_code == 401
    assert expired.headers.get("www-authenticate") == "Bearer"
    assert expired.json()["error"]["message"] == "Token has expired"

    # Token signed with wrong secret
    forged = jwt.encode(
        {
            "sub": user_id,
            "jti": "forged-jti",
            "type": "access",
            "iss": test_settings.jwt_issuer,
            "iat": 1700000000,
            "exp": 9999999999,
        },
        "a-different-secret-key-that-is-32-chars-long!",
        algorithm=test_settings.jwt_algorithm,
    )
    forged_resp = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {forged}"},
    )
    assert forged_resp.status_code == 401

    # Wrong token type (simulates future refresh token misused on access route)
    wrong_type = jwt.encode(
        {
            "sub": user_id,
            "jti": "refresh-jti",
            "type": "refresh",
            "iss": test_settings.jwt_issuer,
            "iat": 1700000000,
            "exp": 9999999999,
        },
        test_settings.jwt_secret_key.get_secret_value(),
        algorithm=test_settings.jwt_algorithm,
    )
    wrong_type_resp = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {wrong_type}"},
    )
    assert wrong_type_resp.status_code == 401


async def test_logout_revokes_token_and_rejects_subsequent_requests(
    async_client: AsyncClient,
) -> None:
    await async_client.post(
        "/api/v1/auth/register",
        json={"email": "grace@example.com", "password": "SecurePassword123!"},
    )
    login = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "grace@example.com", "password": "SecurePassword123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    # Token works before logout.
    me = await async_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert me.status_code == 200

    # Logout revokes the token.
    logout = await async_client.post(
        "/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"}
    )
    assert logout.status_code == 204

    # Revoked token is rejected by /me.
    me_after = await async_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert me_after.status_code == 401

    # Revoked token is rejected by a protected endpoint.
    org = await async_client.post(
        "/api/v1/organizations",
        json={"name": "Acme", "slug": "acme", "max_agents": 5},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert org.status_code == 401


async def test_logout_without_token_is_rejected(async_client: AsyncClient) -> None:
    logout = await async_client.post("/api/v1/auth/logout")
    assert logout.status_code == 401
