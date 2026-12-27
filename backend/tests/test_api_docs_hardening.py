"""Tests for production API documentation hardening (Phase 7.3A)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _settings(environment: str) -> Settings:
    return Settings(
        environment=environment,
        database_url="postgresql+asyncpg://user:pass@localhost:5432/testdb",
        jwt_secret_key="x" * 40,
        cors_origins=["http://localhost:3000"],
    )


def test_docs_disabled_in_production() -> None:
    app = create_app(settings=_settings("production"))
    client = TestClient(app)
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_docs_enabled_in_development() -> None:
    app = create_app(settings=_settings("development"))
    client = TestClient(app)
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_health_still_works_in_production() -> None:
    app = create_app(settings=_settings("production"))
    client = TestClient(app)
    assert client.get("/health").status_code == 200
