"""HTTP request correlation ID and operational metrics middleware."""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import log_context
from app.core.metrics import MetricsRegistry

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"^[a-zA-Z0-9_-]{8,128}$")
_QUIET_PATHS = frozenset({"/health", "/ready", "/api/v1/health", "/api/v1/ready"})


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
            response.headers[REQUEST_ID_HEADER] = request_id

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
