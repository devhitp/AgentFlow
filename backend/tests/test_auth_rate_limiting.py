"""Auth endpoint rate-limit tests (per-IP and per-email, SQLite)."""

from __future__ import annotations

import pytest
from httpx2 import ASGITransport, AsyncClient

from app.api.deps import _client_ip
from app.core.config import Settings
from app.core.rate_limit import FixedWindowRateLimiter, RateLimitExceeded
from app.db.session import DatabaseManager


def test_rate_limiter_allows_attempts_up_to_limit() -> None:
    limiter = FixedWindowRateLimiter(max_attempts=3, window_seconds=60)
    for i in range(3):
        assert limiter.record_attempt(scope="auth:ip", identifier="1.2.3.4") == i + 1


def test_rate_limiter_rejects_beyond_limit() -> None:
    limiter = FixedWindowRateLimiter(max_attempts=3, window_seconds=60)
    for _ in range(3):
        limiter.record_attempt(scope="auth:ip", identifier="1.2.3.4")
    try:
        limiter.record_attempt(scope="auth:ip", identifier="1.2.3.4")
    except RateLimitExceeded as exc:
        assert exc.retry_after_seconds >= 1
    else:  # pragma: no cover - defensive
        raise AssertionError("expected RateLimitExceeded")


def test_rate_limiter_is_scoped_by_identifier() -> None:
    limiter = FixedWindowRateLimiter(max_attempts=2, window_seconds=60)
    limiter.record_attempt(scope="auth:ip", identifier="1.2.3.4")
    limiter.record_attempt(scope="auth:ip", identifier="1.2.3.4")
    # A different identifier is not affected by the first one's limit.
    assert limiter.record_attempt(scope="auth:ip", identifier="5.6.7.8") == 1


def test_client_ip_returns_direct_when_no_trusted_proxy() -> None:
    from types import SimpleNamespace

    request = SimpleNamespace(client=SimpleNamespace(host="10.0.0.5"), headers={})
    settings = SimpleNamespace(trusted_proxy_ips=frozenset())
    assert _client_ip(request, settings) == "10.0.0.5"


def test_memory_is_bounded_by_max_keys() -> None:
    limiter = FixedWindowRateLimiter(max_attempts=5, window_seconds=60, max_keys=3)
    for i in range(4):
        limiter.record_attempt(scope="auth:ip", identifier=f"10.0.0.{i}")
    assert len(limiter) <= 3


def test_client_ip_uses_x_forwarded_for_when_trusted_proxy() -> None:
    from types import SimpleNamespace

    # Direct peer is a trusted proxy; X-Forwarded-For chain resolves to client.
    request = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.1"),
        headers={"x-forwarded-for": "203.0.113.5, 10.0.0.2"},
    )
    settings = SimpleNamespace(trusted_proxy_ips=["10.0.0.0/8", "127.0.0.1"])
    assert _client_ip(request, settings) == "203.0.113.5"


def test_client_ip_ignores_xff_when_not_trusted_proxy() -> None:
    from types import SimpleNamespace

    request = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.5"),
        headers={"x-forwarded-for": "203.0.113.5"},
    )
    settings = SimpleNamespace(trusted_proxy_ips=["127.0.0.1"])
    assert _client_ip(request, settings) == "10.0.0.5"


def test_rate_limiter_evicts_oldest_key_when_at_capacity() -> None:
    limiter = FixedWindowRateLimiter(max_attempts=5, window_seconds=60, max_keys=2)
    limiter.record_attempt(scope="auth:ip", identifier="10.0.0.1")
    limiter.record_attempt(scope="auth:ip", identifier="10.0.0.2")
    limiter.record_attempt(scope="auth:ip", identifier="10.0.0.3")  # evicts 10.0.0.1
    assert len(limiter) <= 2
    assert ("auth:ip", "10.0.0.1") not in limiter._windows
    assert ("auth:ip", "10.0.0.3") in limiter._windows


def test_rate_limiter_expires_after_window() -> None:
    import time as _time

    limiter = FixedWindowRateLimiter(max_attempts=2, window_seconds=1)
    limiter.record_attempt(scope="auth:ip", identifier="10.0.0.1")
    limiter.record_attempt(scope="auth:ip", identifier="10.0.0.1")
    try:
        limiter.record_attempt(scope="auth:ip", identifier="10.0.0.1")
    except RateLimitExceeded:
        pass
    else:  # pragma: no cover - defensive
        raise AssertionError("expected RateLimitExceeded")

    _time.sleep(1.1)  # window expires
    # After expiry the identifier starts fresh at count 1.
    assert limiter.record_attempt(scope="auth:ip", identifier="10.0.0.1") == 1


def _low_limit_settings(database_url: str) -> Settings:
    return Settings(
        app_name="AgentFlow API",
        app_version="1.0.0",
        environment="test",
        debug=False,
        log_level="WARNING",
        cors_origins=["http://localhost:3000"],
        database_url=database_url,
        jwt_secret_key="test-only-jwt-secret-key-minimum-32-chars!",
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
        allow_registration=True,
        auth_rate_limit_max_attempts=2,
        _env_file=None,
    )


@pytest.mark.anyio
async def test_login_rate_limits_returns_429(
    db_manager: DatabaseManager, test_settings: Settings
) -> None:
    """Repeated login attempts eventually return 429 with Retry-After."""
    from app.main import create_app

    app = create_app(settings=_low_limit_settings(test_settings.database_url))
    await app.state.db.dispose()
    app.state.db = db_manager
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        statuses = []
        for _ in range(10):
            response = await client.post(
                "/api/v1/auth/login",
                json={"email": "attacker@example.com", "password": "wrong-password"},
            )
            statuses.append(response.status_code)
            if response.status_code == 429:
                assert "retry-after" in response.headers
                break
        assert 429 in statuses, f"expected a 429; got {statuses}"


@pytest.mark.anyio
async def test_register_rate_limits_unknown_email(
    db_manager: DatabaseManager, test_settings: Settings
) -> None:
    """Registration rate-limit counts even for unknown emails (anti-enumeration)."""
    from app.main import create_app

    app = create_app(settings=_low_limit_settings(test_settings.database_url))
    await app.state.db.dispose()
    app.state.db = db_manager
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        statuses = []
        for _ in range(10):
            response = await client.post(
                "/api/v1/auth/register",
                json={"email": "unknown-attacker@example.com", "password": "SecurePassword123!"},
            )
            statuses.append(response.status_code)
            if response.status_code == 429:
                assert "retry-after" in response.headers
                break
        assert 429 in statuses, f"expected a 429; got {statuses}"
