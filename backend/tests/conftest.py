"""Shared pytest fixtures for isolated backend database and API tests."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path

# Provide safe test-only defaults before app.main is imported at collection time.
TEST_JWT_SECRET = "test-only-jwt-secret-key-minimum-32-chars!"
os.environ.setdefault("AGENTFLOW_ENVIRONMENT", "test")
os.environ.setdefault("AGENTFLOW_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("AGENTFLOW_JWT_SECRET_KEY", TEST_JWT_SECRET)

import pytest  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from httpx2 import ASGITransport, AsyncClient  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.db.session import DatabaseManager  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402


def build_test_settings(database_url: str) -> Settings:
    """Build isolated Settings for test execution.

    Registration is enabled and env file loading is disabled in the test
    environment so API tests behave deterministically regardless of production
    defaults loaded from the root ``.env`` file.
    """
    return Settings(
        app_name="AgentFlow API",
        app_version="1.0.0",
        environment="test",
        debug=False,
        log_level="WARNING",
        cors_origins=["http://localhost:3000"],
        database_url=database_url,
        jwt_secret_key=TEST_JWT_SECRET,
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
        allow_registration=True,
        # Tests issue many auth requests in-process; set the max allowed limit so
        # the per-process rate limiter does not interfere with test isolation.
        # Production default remains 10 attempts per window.
        auth_rate_limit_max_attempts=1000,
        _env_file=None,
    )


@pytest.fixture
def test_database_url(tmp_path: Path) -> str:
    """Return an isolated per-test SQLite database URL for ordinary backend tests.

    Live PostgreSQL integration tests in ``test_postgres_integration.py`` opt into
    ``AGENTFLOW_TEST_DATABASE_URL`` directly (strictly guarded to ``agentflow_test``)
    and manage schema lifecycle through Alembic. Keeping ordinary ``db_manager``
    fixtures on per-test SQLite prevents ``Base.metadata.drop_all()`` from drifting
    ``alembic_version`` or running SQLite-specific test vectors/assertions against
    PostgreSQL when ``AGENTFLOW_TEST_DATABASE_URL`` is exported in the shell.
    """
    db_file = tmp_path / "test_agentflow.db"
    return f"sqlite+aiosqlite:///{db_file.as_posix()}"


@pytest.fixture
def test_settings(test_database_url: str) -> Settings:
    """Provide isolated application settings for test execution."""
    return build_test_settings(test_database_url)


@pytest.fixture
async def db_manager(test_settings: Settings) -> AsyncIterator[DatabaseManager]:
    """Create a fresh schema for each test and tear it down afterwards."""
    manager = DatabaseManager(test_settings)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield manager
    finally:
        async with manager.engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await manager.dispose()


@pytest.fixture
def app_instance(test_settings: Settings) -> FastAPI:
    """Create a FastAPI app instance wired to isolated test settings."""
    return create_app(settings=test_settings)


@pytest.fixture
def client(app_instance: FastAPI) -> TestClient:
    """Create a synchronous FastAPI test client for non-DB routes."""
    with TestClient(app_instance) as test_client:
        yield test_client


@pytest.fixture
async def async_client(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> AsyncIterator[AsyncClient]:
    """Create an async HTTP client backed by an initialized isolated test database."""
    app = create_app(settings=test_settings)
    await app.state.db.dispose()
    app.state.db = db_manager

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client
