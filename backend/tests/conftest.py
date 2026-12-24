"""Shared pytest fixtures for backend API tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Provide isolated application settings for test execution."""
    return Settings(
        app_name="AgentFlow API",
        app_version="0.1.0",
        environment="test",
        debug=False,
        log_level="WARNING",
        cors_origins=["http://localhost:3000"],
    )


@pytest.fixture
def client(test_settings: Settings) -> TestClient:
    """Create a FastAPI test client wired to isolated test settings."""
    app = create_app(settings=test_settings)
    with TestClient(app) as test_client:
        yield test_client
