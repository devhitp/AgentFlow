"""Sprint 15 tests: fail-closed production settings validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings

_STRONG_SECRET = "9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c5b4a3928"


def test_production_rejects_debug_wildcard_cors_sqlite_and_placeholder_secrets() -> None:
    # Debug enabled
    with pytest.raises(ValidationError, match="AGENTFLOW_DEBUG"):
        Settings(
            environment="production",
            debug=True,
            database_url="postgresql+asyncpg://u:p@db.internal:5432/agentflow",
            jwt_secret_key=_STRONG_SECRET,
            cors_origins=["https://agentflow.internal"],
        )

    # Wildcard CORS
    with pytest.raises(ValidationError, match="AGENTFLOW_CORS_ORIGINS"):
        Settings(
            environment="production",
            database_url="postgresql+asyncpg://u:p@db.internal:5432/agentflow",
            jwt_secret_key=_STRONG_SECRET,
            cors_origins=["*"],
        )

    # Empty CORS
    with pytest.raises(ValidationError, match="AGENTFLOW_CORS_ORIGINS"):
        Settings(
            environment="production",
            database_url="postgresql+asyncpg://u:p@db.internal:5432/agentflow",
            jwt_secret_key=_STRONG_SECRET,
            cors_origins=[],
        )

    # SQLite rejected outside test
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg://"):
        Settings(
            environment="production",
            database_url="sqlite+aiosqlite:///./prod.db",
            jwt_secret_key=_STRONG_SECRET,
            cors_origins=["https://agentflow.internal"],
        )

    # Placeholder JWT secret rejected
    with pytest.raises(ValidationError, match="placeholder"):
        Settings(
            environment="production",
            database_url="postgresql+asyncpg://u:p@db.internal:5432/agentflow",
            jwt_secret_key="change-me-to-a-very-long-production-secret-123456",
            cors_origins=["https://agentflow.internal"],
        )


def test_valid_production_settings_pass() -> None:
    cfg = Settings(
        environment="production",
        debug=False,
        database_url="postgresql+asyncpg://u:p@db.internal:5432/agentflow",
        jwt_secret_key=_STRONG_SECRET,
        cors_origins=["https://agentflow.internal"],
        allow_registration=False,
    )
    assert cfg.resolved_log_format() == "json"
