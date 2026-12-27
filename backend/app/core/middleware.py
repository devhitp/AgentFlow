"""HTTP request correlation ID and operational metrics middleware."""

from __future__ import annotations

import ipaddress
import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import Settings
from app.core.logging import log_context
from app.core.metrics import MetricsRegistry

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"^[a-zA-Z0-9_-]{8,128}$")
_QUIET_PATHS = frozenset({"/health", "/ready", "/api/v1/health", "/api/v1/ready"})

_API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'self';"


def _is_trusted_proxy(ip_str: str, trusted: list) -> bool:
    """Return True if ip_str matches any trusted proxy entry (literal IP or CIDR)."""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    for entry in trusted:
        if isinstance(entry, type(ipaddress.ip_network("127.0.0.0/8", strict=False))):
            if ip in entry:
                return True
        elif ip == entry:
            return True
    return False


def _parse_trusted_proxies(trusted: list) -> list:
    """Parse trusted proxy entries into ip_address/ip_network objects."""
    parsed = []
    for entry in trusted:
        entry = entry.strip()
        if "/" in entry:
            parsed.append(ipaddress.ip_network(entry, strict=False))
        else:
            parsed.append(ipaddress.ip_address(entry))
    return parsed


def _is_secure_request(request: Request, settings: Settings) -> bool:
    """HTTPS detection honoring a trusted TLS-terminating proxy only.

    x-forwarded-proto is trusted only when the direct connection IP is a
    configured trusted proxy; otherwise a client could spoof HTTPS over plain
    HTTP.
    """
    if request.url.scheme == "https":
        return True
    direct = request.client.host if request.client else ""
    trusted = _parse_trusted_proxies(settings.trusted_proxy_ips)
    if not _is_trusted_proxy(direct, trusted):
        return False
    return request.headers.get("x-forwarded-proto") == "https"


def _set_security_headers(response: Response, is_https: bool) -> None:
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = _API_CSP
    if is_https:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"


def resolve_request_id(raw: str | None) -> str:
    """Accept a valid caller-supplied request ID; otherwise generate a secure UUID hex."""
    if raw:
        candidate = raw.strip()
        if _VALID_REQUEST_ID.match(candidate):
            return candidate
    return uuid.uuid4().hex


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attaches validated X-Request-ID correlation context and observes API metrics."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = request_id
        metrics: MetricsRegistry | None = getattr(request.app.state, "metrics", None)

        started = time.perf_counter()
        with log_context(request_id=request_id):
            response = await call_next(request)
            duration_ms = (time.perf_counter() - started) * 1000.0
            settings: Settings = request.app.state.settings
            response.headers[REQUEST_ID_HEADER] = request_id
            response.headers["Vary"] = "X-Forwarded-Proto"
            _set_security_headers(response, _is_secure_request(request, settings))

            if metrics is not None:
                metrics.observe_api_request(
                    method=request.method,
                    status_code=response.status_code,
                    duration_ms=duration_ms,
                )

            if request.url.path not in _QUIET_PATHS or response.status_code >= 400:
                logger.info(
                    "HTTP %s %s -> %d (%.1fms)",
                    request.method,
                    request.url.path,
                    response.status_code,
                    duration_ms,
                )
            return response
