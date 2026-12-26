"""Tests for the health endpoint, configuration parsing, and error handlers."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import AppError
from app.main import create_app
from tests.conftest import TEST_JWT_SECRET


def test_health_endpoint_returns_ok_payload(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "AgentFlow API"
    assert payload["version"] == "1.0.0"
    assert payload["environment"] == "test"

    parsed_timestamp = datetime.fromisoformat(payload["timestamp"])
    assert parsed_timestamp.tzinfo is not None


def test_health_endpoint_reflects_custom_settings() -> None:
    custom_settings = Settings(
        app_name="AgentFlow Custom",
        app_version="0.2.0",
        environment="staging",
        log_level="ERROR",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/agentflow",
        jwt_secret_key=TEST_JWT_SECRET,
    )
    app = create_app(settings=custom_settings)

    with TestClient(app) as test_client:
        response = test_client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "AgentFlow Custom"
    assert payload["version"] == "0.2.0"
    assert payload["environment"] == "staging"


def test_not_found_returns_standard_error_envelope(client: TestClient) -> None:
    response = client.get("/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "http_404",
            "message": "Not Found",
        }
    }


def test_app_error_handler_returns_structured_response(test_settings: Settings) -> None:
    app = create_app(settings=test_settings)

    @app.get("/raise-app-error")
    async def raise_app_error() -> None:
        raise AppError("Invalid agent reference", code="invalid_agent", status_code=400)

    with TestClient(app) as test_client:
        response = test_client.get("/raise-app-error")

    assert response.status_code == 400
    assert response.json() == {
        "error": {
            "code": "invalid_agent",
            "message": "Invalid agent reference",
        }
    }


def test_unhandled_exception_does_not_leak_internal_details(test_settings: Settings) -> None:
    app = create_app(settings=test_settings)

    @app.get("/raise-unexpected")
    async def raise_unexpected() -> None:
        raise RuntimeError("sensitive internal detail")

    with TestClient(app, raise_server_exceptions=False) as test_client:
        response = test_client.get("/raise-unexpected")

    assert response.status_code == 500
    body = response.json()
    assert body == {
        "error": {
            "code": "internal_server_error",
            "message": "An unexpected internal error occurred",
        }
    }
    assert "sensitive internal detail" not in response.text


def test_settings_parse_cors_origins_formats() -> None:
    base = {
        "environment": "test",
        "database_url": "sqlite+aiosqlite:///:memory:",
        "jwt_secret_key": TEST_JWT_SECRET,
    }
    csv_settings = Settings(cors_origins="http://localhost:3000, https://example.com", **base)
    assert csv_settings.cors_origins == ["http://localhost:3000", "https://example.com"]

    json_settings = Settings(cors_origins='["http://localhost:3000"]', **base)
    assert json_settings.cors_origins == ["http://localhost:3000"]

    empty_settings = Settings(cors_origins="", **base)
    assert empty_settings.cors_origins == []


def test_settings_reject_short_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings(
            environment="test",
            database_url="sqlite+aiosqlite:///:memory:",
            jwt_secret_key="too-short",
        )


def test_settings_reject_non_postgres_url_outside_test() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg://"):
        Settings(
            environment="development",
            database_url="sqlite+aiosqlite:///:memory:",
            jwt_secret_key=TEST_JWT_SECRET,
        )
