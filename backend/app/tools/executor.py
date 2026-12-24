"""Safe bounded tool executor enforcing permissions, schema validation, and timeouts."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from pydantic import ValidationError

from app.tools.registry import ToolRegistry, UnknownToolError
from app.tools.schemas import ToolCallRequest, ToolExecutionResult


def _safe_json_dumps(value: Any, *, max_bytes: int) -> tuple[str, bool]:
    """Serialize a value to compact JSON, indicating whether it exceeded max_bytes."""
    try:
        serialized = json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        serialized = json.dumps({"error": "unserializable_value"})
    encoded_len = len(serialized.encode("utf-8"))
    if encoded_len <= max_bytes:
        return serialized, False
    return serialized, True


def _sanitize_error_json(code: str, message: str) -> str:
    return json.dumps({"error": code, "message": message}, ensure_ascii=False)


def _bound_raw_arguments(arguments: Any, max_bytes: int) -> tuple[str, bool]:
    """Produce a safe bounded JSON string for audit persistence without raising."""
    serialized, oversized = _safe_json_dumps(arguments, max_bytes=max_bytes)
    if not oversized:
        return serialized, False
    return json.dumps({"truncated": True, "reason": "argument_size_limit_exceeded"}), True


class ToolExecutor:
    """Validates, authorizes, bounds, and executes registered tools."""

    def __init__(
        self,
        registry: ToolRegistry,
        *,
        default_timeout_seconds: float = 5.0,
        max_argument_bytes: int = 8192,
        max_output_bytes: int = 8192,
    ) -> None:
        self._registry = registry
        self._default_timeout_seconds = default_timeout_seconds
        self._max_argument_bytes = max_argument_bytes
        self._max_output_bytes = max_output_bytes

    async def execute(
        self,
        call: ToolCallRequest,
        *,
        allowed_tools: frozenset[str],
    ) -> ToolExecutionResult:
        """Execute a single tool call if registered, authorized, and valid."""
        started = time.perf_counter()
        raw_args_json, args_oversized = _bound_raw_arguments(
            call.arguments,
            self._max_argument_bytes,
        )

        def _duration_ms() -> int:
            return max(0, int((time.perf_counter() - started) * 1000))

        # 1. Verify tool exists in explicit registry.
        try:
            tool = self._registry.get(call.name)
        except UnknownToolError:
            err_msg = f"Tool '{call.name[:64]}' is not registered."
            return ToolExecutionResult(
                tool_name=call.name[:64],
                status="failed",
                arguments_json=raw_args_json,
                output_json=None,
                error_code="unknown_tool",
                error_message=err_msg,
                duration_ms=_duration_ms(),
                model_content=_sanitize_error_json("unknown_tool", err_msg),
            )

        # 2. Enforce agent-level allowlist permission.
        if tool.name not in allowed_tools:
            err_msg = f"Tool '{tool.name}' is not enabled for this agent."
            return ToolExecutionResult(
                tool_name=tool.name,
                status="failed",
                arguments_json=raw_args_json,
                output_json=None,
                error_code="tool_not_authorized",
                error_message=err_msg,
                duration_ms=_duration_ms(),
                model_content=_sanitize_error_json("tool_not_authorized", err_msg),
            )

        # 3. Enforce argument payload size limit.
        if args_oversized or not isinstance(call.arguments, dict):
            err_msg = (
                "Tool arguments exceed the maximum allowed size."
                if args_oversized
                else "Tool arguments must be a JSON object."
            )
            code = "arguments_too_large" if args_oversized else "invalid_arguments"
            return ToolExecutionResult(
                tool_name=tool.name,
                status="failed",
                arguments_json=raw_args_json,
                output_json=None,
                error_code=code,
                error_message=err_msg,
                duration_ms=_duration_ms(),
                model_content=_sanitize_error_json(code, err_msg),
            )

        # 4. Strictly validate arguments against tool's Pydantic schema.
        try:
            validated_args = tool.args_model.model_validate(call.arguments)
        except ValidationError:
            err_msg = f"Arguments for tool '{tool.name}' failed schema validation."
            return ToolExecutionResult(
                tool_name=tool.name,
                status="failed",
                arguments_json=raw_args_json,
                output_json=None,
                error_code="invalid_arguments",
                error_message=err_msg,
                duration_ms=_duration_ms(),
                model_content=_sanitize_error_json("invalid_arguments", err_msg),
            )

        validated_args_json, _ = _safe_json_dumps(
            validated_args.model_dump(mode="json"),
            max_bytes=self._max_argument_bytes,
        )

        # 5. Execute with bounded timeout.
        timeout = min(tool.timeout_seconds, self._default_timeout_seconds)
        try:
            raw_output = await asyncio.wait_for(tool.execute(validated_args), timeout=timeout)
        except TimeoutError:
            err_msg = f"Tool '{tool.name}' timed out after {timeout:.1f}s."
            return ToolExecutionResult(
                tool_name=tool.name,
                status="failed",
                arguments_json=validated_args_json,
                output_json=None,
                error_code="tool_timeout",
                error_message=err_msg,
                duration_ms=_duration_ms(),
                model_content=_sanitize_error_json("tool_timeout", err_msg),
            )
        except ValueError as exc:
            # Domain/input validation errors from safe tools (e.g., division by zero).
            safe_msg = str(exc)[:300] or f"Invalid input for tool '{tool.name}'."
            return ToolExecutionResult(
                tool_name=tool.name,
                status="failed",
                arguments_json=validated_args_json,
                output_json=None,
                error_code="tool_input_error",
                error_message=safe_msg,
                duration_ms=_duration_ms(),
                model_content=_sanitize_error_json("tool_input_error", safe_msg),
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            # Never leak stack traces or internal exception messages.
            err_msg = f"Tool '{tool.name}' failed during execution."
            return ToolExecutionResult(
                tool_name=tool.name,
                status="failed",
                arguments_json=validated_args_json,
                output_json=None,
                error_code="tool_execution_error",
                error_message=err_msg,
                duration_ms=_duration_ms(),
                model_content=_sanitize_error_json("tool_execution_error", err_msg),
            )

        # 6. Serialize and enforce maximum output size.
        output_json, output_oversized = _safe_json_dumps(
            raw_output,
            max_bytes=self._max_output_bytes,
        )
        if output_oversized:
            err_msg = f"Output from tool '{tool.name}' exceeded maximum allowed size."
            return ToolExecutionResult(
                tool_name=tool.name,
                status="failed",
                arguments_json=validated_args_json,
                output_json=None,
                error_code="output_too_large",
                error_message=err_msg,
                duration_ms=_duration_ms(),
                model_content=_sanitize_error_json("output_too_large", err_msg),
            )

        return ToolExecutionResult(
            tool_name=tool.name,
            status="succeeded",
            arguments_json=validated_args_json,
            output_json=output_json,
            error_code=None,
            error_message=None,
            duration_ms=_duration_ms(),
            model_content=output_json,
        )
