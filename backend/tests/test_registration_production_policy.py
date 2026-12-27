"""Tests for the production fail-closed registration policy."""

from __future__ import annotations

import pytest

from app.core.config import Settings

TEST_JWT_SECRET = "test-only-jwt-secret-key-minimum-32-chars!"


def _make_settings(**overrides) -> Settings:
    base = dict(
        app_name="AgentFlow API",
        app_version="1.0.0",
        environment="development",
        debug=False,
        log_level="WARNING",
        cors_origins=["http://localhost:3000"],
        database_url="postgresql+asyncpg://u:p@localhost/db",
        jwt_secret_key=TEST_JWT_SECRET,
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
        _env_file=None,
    )
    base.update(overrides)
    return Settings(**base)


def test_development_registration_enabled_accepted() -> None:
    settings = _make_settings(environment="development", allow_registration=True)
    assert settings.allow_registration is True


def test_development_registration_disabled_accepted() -> None:
    settings = _make_settings(environment="development", allow_registration=False)
    assert settings.allow_registration is False


def test_production_registration_disabled_accepted() -> None:
    settings = _make_settings(
        environment="production",
        allow_registration=False,
        cors_origins=["https://example.com"],
    )
    assert settings.allow_registration is False


_REJECTION_MESSAGE = "AGENTFLOW_ALLOW_REGISTRATION must be false in production"


def test_production_registration_enabled_rejected() -> None:
    with pytest.raises(ValueError, match=_REJECTION_MESSAGE):
        _make_settings(
            environment="production",
            allow_registration=True,
            cors_origins=["https://example.com"],
        )


def test_production_missing_registration_variable_defaults_disabled() -> None:
    # Fail-closed default: omitting the variable in production yields disabled
    # registration (accepted, not rejected), never silently enabling sign-up.
    settings = _make_settings(
        environment="production",
        cors_origins=["https://example.com"],
    )
    assert settings.allow_registration is False
