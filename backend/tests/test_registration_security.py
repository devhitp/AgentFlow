"""Tests for the configurable public registration switch."""

from __future__ import annotations

from httpx2 import AsyncClient

from app.core.config import Settings


async def test_registration_succeeds_when_enabled(
    async_client: AsyncClient, test_settings: Settings
) -> None:
    response = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "reg-enabled@example.com", "password": "SecurePassword123!"},
    )
    assert response.status_code == 201
    assert response.json()["email"] == "reg-enabled@example.com"


async def test_registration_rejected_when_disabled(
    async_client: AsyncClient,
    test_settings: Settings,
) -> None:
    test_settings.allow_registration = False

    response = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "reg-disabled@example.com", "password": "SecurePassword123!"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "registration_disabled"
    assert response.json()["error"]["message"] == "Public registration is disabled"


async def test_disabled_registration_does_not_lookup_user(
    async_client: AsyncClient,
    test_settings: Settings,
    monkeypatch,
) -> None:
    test_settings.allow_registration = False

    called = {"db": False}

    async def fake_get_user_by_email(self, email):
        called["db"] = True
        return None

    monkeypatch.setattr("app.services.auth.AuthService.get_user_by_email", fake_get_user_by_email)

    response = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "reg-nodb@example.com", "password": "SecurePassword123!"},
    )
    assert response.status_code == 403
    assert called["db"] is False


async def test_login_still_works_when_registration_disabled(
    async_client: AsyncClient,
    test_settings: Settings,
) -> None:
    await async_client.post(
        "/api/v1/auth/register",
        json={"email": "login-disabled@example.com", "password": "SecurePassword123!"},
    )

    test_settings.allow_registration = False

    response = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "login-disabled@example.com", "password": "SecurePassword123!"},
    )
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
