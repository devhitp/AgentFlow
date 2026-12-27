"""API security-header middleware tests."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.middleware import RequestContextMiddleware


def _make_app(https: bool = False) -> FastAPI:
    app = FastAPI()
    app.state.settings = Settings(
        database_url="sqlite+aiosqlite:///:memory:",
        jwt_secret_key="test-only-jwt-secret-key-minimum-32-chars!",
        trusted_proxy_ips=[],
    )
    app.add_middleware(RequestContextMiddleware)

    @app.get("/ping")
    def ping():
        return {"ok": True}

    return app


def test_security_headers_present() -> None:
    client = TestClient(_make_app())
    response = client.get("/ping")
    assert response.status_code == 200
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "base-uri 'self'" in csp
    assert csp.count("base-uri 'self'") == 1
    # The API CSP deliberately carries no script-src; scripts are not allowed.
    assert "script-src" not in csp


def test_security_headers_hsts_on_https() -> None:
    client = TestClient(_make_app(), base_url="https://testserver")
    response = client.get("/ping")
    assert response.status_code == 200
    assert response.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"
