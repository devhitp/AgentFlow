"""Structured JSON/console logging with correlation IDs and sensitive-data redaction."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, Literal

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
execution_id_var: ContextVar[str | None] = ContextVar("execution_id", default=None)
workflow_id_var: ContextVar[str | None] = ContextVar("workflow_id", default=None)
job_id_var: ContextVar[str | None] = ContextVar("job_id", default=None)
worker_id_var: ContextVar[str | None] = ContextVar("worker_id", default=None)
agent_id_var: ContextVar[str | None] = ContextVar("agent_id", default=None)
user_id_var: ContextVar[str | None] = ContextVar("user_id", default=None)

_CONTEXT_VARS: dict[str, ContextVar[str | None]] = {
    "request_id": request_id_var,
    "execution_id": execution_id_var,
    "workflow_id": workflow_id_var,
    "job_id": job_id_var,
    "worker_id": worker_id_var,
    "agent_id": agent_id_var,
    "user_id": user_id_var,
}

_SENSITIVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-+/=]+", re.IGNORECASE),
    re.compile(r"(postgresql(?:\+\w+)?://[^:\s]+:)[^@\s]+(@)", re.IGNORECASE),
    re.compile(r"((?:password|secret|token|api[_-]?key)\s*[=:]\s*)['\"]?[^\s,'\"]+", re.IGNORECASE),
)

_SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "hashed_password",
        "token",
        "access_token",
        "jwt",
        "secret",
        "jwt_secret_key",
        "api_key",
        "authorization",
        "database_url",
        "prompt",
        "system_prompt",
        "response",
        "output_message",
        "input_message",
        "embedding",
        "embeddings",
    }
)


def redact_text(value: str) -> str:
    """Redact credentials, bearer tokens, and URL passwords from log strings."""
    cleaned = value
    cleaned = _SENSITIVE_PATTERNS[0].sub(r"\1[REDACTED]", cleaned)
    cleaned = _SENSITIVE_PATTERNS[1].sub(r"\1[REDACTED]\2", cleaned)
    cleaned = _SENSITIVE_PATTERNS[2].sub(r"\1[REDACTED]", cleaned)
    return cleaned


def sanitize_log_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Drop or mask sensitive keys from structured metadata dicts."""
    safe: dict[str, Any] = {}
    for key, val in fields.items():
        if key.lower() in _SENSITIVE_KEYS:
            safe[key] = "[REDACTED]"
        elif isinstance(val, str):
            safe[key] = redact_text(val)[:500]
        elif isinstance(val, (int, float, bool)) or val is None:
            safe[key] = val
        elif isinstance(val, dict):
            safe[key] = sanitize_log_fields(val)
        else:
            safe[key] = redact_text(str(val))[:256]
    return safe


def current_correlation_fields() -> dict[str, str]:
    """Return all currently bound non-empty correlation identifiers."""
    out: dict[str, str] = {}
    for name, var in _CONTEXT_VARS.items():
        val = var.get()
        if val:
            out[name] = val
    return out


@contextmanager
def log_context(**kwargs: object) -> Iterator[None]:
    """Bind correlation identifiers for the duration of a request or worker job."""
    tokens: list[tuple[ContextVar[str | None], Any]] = []
    for name, val in kwargs.items():
        var = _CONTEXT_VARS.get(name)
        if var is None or val is None:
            continue
        tokens.append((var, var.set(str(val))))
    try:
        yield
    finally:
        for var, token in reversed(tokens):
            var.reset(token)


class JsonLogFormatter(logging.Formatter):
    """Emits single-line structured JSON records with correlation IDs and redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }
        payload.update(current_correlation_fields())
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


class ConsoleLogFormatter(logging.Formatter):
    """Readable console formatter appending correlation identifiers when bound."""

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        msg = redact_text(record.getMessage())
        corr = current_correlation_fields()
        corr_str = " ".join(f"{k}={v}" for k, v in corr.items())
        line = f"{ts} | {record.levelname:<8} | {record.name} | {msg}"
        if corr_str:
            line = f"{line} | {corr_str}"
        if record.exc_info:
            line = f"{line}\n{redact_text(self.formatException(record.exc_info))}"
        return line


_AGENTFLOW_HANDLER_TAG = "_agentflow_managed_handler"


def configure_logging(
    log_level: str,
    *,
    log_format: Literal["console", "json"] = "console",
) -> None:
    """Idempotently configure structured logging without duplicate handlers."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    formatter: logging.Formatter = (
        JsonLogFormatter() if log_format == "json" else ConsoleLogFormatter()
    )

    managed = [h for h in root_logger.handlers if getattr(h, _AGENTFLOW_HANDLER_TAG, False)]
    if managed:
        for handler in managed:
            handler.setFormatter(formatter)
            handler.setLevel(level)
    elif not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        handler.setLevel(level)
        setattr(handler, _AGENTFLOW_HANDLER_TAG, True)
        root_logger.addHandler(handler)

    logging.getLogger("uvicorn.access").setLevel(level)
