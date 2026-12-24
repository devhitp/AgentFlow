"""Tests for tool registry, built-in safe tools, ToolExecutor, and agent tool binding APIs."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

import pytest
from httpx2 import ASGITransport, AsyncClient
from pydantic import BaseModel, ConfigDict

from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from app.tools import (
    DuplicateToolError,
    ToolCallRequest,
    ToolExecutor,
    ToolRegistry,
    UnknownToolError,
    create_default_registry,
)
from app.tools.builtin import CalculatorTool, CurrentDatetimeTool
from app.tools.builtin.calculator import MAX_EXPRESSION_LENGTH


class _SlowArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delay: float = 1.0


class _SlowTool:
    name = "slow_tool"
    description = "Sleeps to test timeout enforcement."
    permission = "read_only"
    timeout_seconds = 0.05
    args_model = _SlowArgs

    async def execute(self, args: BaseModel) -> dict[str, Any]:
        validated = _SlowArgs.model_validate(args)
        await asyncio.sleep(validated.delay)
        return {"ok": True}


class _ExplodingArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _ExplodingTool:
    name = "exploding_tool"
    description = "Raises an internal error to test sanitization."
    permission = "read_only"
    timeout_seconds = 1.0
    args_model = _ExplodingArgs

    async def execute(self, _args: BaseModel) -> dict[str, Any]:
        raise RuntimeError("secret-internal-database-password")


class _LargeOutputArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _LargeOutputTool:
    name = "large_output_tool"
    description = "Returns oversized JSON to test output bounds."
    permission = "read_only"
    timeout_seconds = 1.0
    args_model = _LargeOutputArgs

    async def execute(self, _args: BaseModel) -> dict[str, Any]:
        return {"data": "x" * 2048}


def test_tool_registry_registration_duplicates_and_lookup() -> None:
    registry = ToolRegistry()
    registry.register(CalculatorTool())
    assert registry.has("calculator") is True
    assert registry.has("missing") is False

    with pytest.raises(DuplicateToolError):
        registry.register(CalculatorTool())

    with pytest.raises(UnknownToolError):
        registry.get("nonexistent")

    default = create_default_registry()
    names = [d.name for d in default.list_definitions()]
    assert names == ["calculator", "current_datetime"]


async def test_calculator_tool_valid_and_invalid_expressions() -> None:
    tool = CalculatorTool()

    for expr, expected in (
        ("2 + 3", 5),
        ("(10 - 3) * 4", 28),
        ("20 / 4", 5),
        ("17 % 5", 2),
        ("-5 + 12.5", 7.5),
        ("10 / 4", 2.5),
    ):
        res = await tool.execute(tool.args_model(expression=expr))
        assert res["result"] == expected

    # Division/modulo by zero, unsupported syntax, code injection attempts, bounds
    for bad_expr in (
        "10 / 0",
        "10 % 0",
        "2 ** 100",
        "__import__('os').system('echo hi')",
        "abs(-5)",
        "1 < 2",
        "1000000000000000000",
        "1 + ",
    ):
        with pytest.raises(ValueError):
            await tool.execute(tool.args_model(expression=bad_expr))

    with pytest.raises(ValueError):
        tool.args_model(expression="1+" * (MAX_EXPRESSION_LENGTH // 2 + 1))


async def test_current_datetime_tool_returns_utc_iso() -> None:
    tool = CurrentDatetimeTool()
    result = await tool.execute(tool.args_model())
    assert result["timezone"] == "UTC"
    parsed = datetime.fromisoformat(result["utc_iso"])
    assert parsed.utcoffset() is not None
    assert parsed.utcoffset().total_seconds() == 0


async def test_tool_executor_enforces_permissions_validation_timeout_and_bounds() -> None:
    registry = create_default_registry()
    registry.register(_SlowTool())
    registry.register(_ExplodingTool())
    registry.register(_LargeOutputTool())

    executor = ToolExecutor(
        registry,
        default_timeout_seconds=1.0,
        max_argument_bytes=256,
        max_output_bytes=512,
    )

    # Enabled valid call
    ok = await executor.execute(
        ToolCallRequest(name="calculator", arguments={"expression": "6 * 7"}),
        allowed_tools=frozenset({"calculator"}),
    )
    assert ok.status == "succeeded"
    assert '"result":42' in (ok.output_json or "")

    # Disabled tool denied even if registered
    denied = await executor.execute(
        ToolCallRequest(name="calculator", arguments={"expression": "2 + 2"}),
        allowed_tools=frozenset(),
    )
    assert denied.status == "failed"
    assert denied.error_code == "tool_not_authorized"

    # Unknown tool denied
    unknown = await executor.execute(
        ToolCallRequest(name="shell_exec", arguments={"cmd": "whoami"}),
        allowed_tools=frozenset({"shell_exec"}),
    )
    assert unknown.status == "failed"
    assert unknown.error_code == "unknown_tool"

    # Invalid extra argument rejected
    bad_args = await executor.execute(
        ToolCallRequest(name="calculator", arguments={"expression": "1+1", "extra": True}),
        allowed_tools=frozenset({"calculator"}),
    )
    assert bad_args.status == "failed"
    assert bad_args.error_code == "invalid_arguments"

    # Oversized arguments rejected
    big_args = await executor.execute(
        ToolCallRequest(name="calculator", arguments={"expression": "1+" * 200}),
        allowed_tools=frozenset({"calculator"}),
    )
    assert big_args.status == "failed"
    assert big_args.error_code == "arguments_too_large"

    # Timeout enforced
    timed_out = await executor.execute(
        ToolCallRequest(name="slow_tool", arguments={"delay": 0.5}),
        allowed_tools=frozenset({"slow_tool"}),
    )
    assert timed_out.status == "failed"
    assert timed_out.error_code == "tool_timeout"

    # Internal exception sanitized
    exploded = await executor.execute(
        ToolCallRequest(name="exploding_tool", arguments={}),
        allowed_tools=frozenset({"exploding_tool"}),
    )
    assert exploded.status == "failed"
    assert exploded.error_code == "tool_execution_error"
    assert "secret-internal-database-password" not in (exploded.error_message or "")
    assert "secret-internal-database-password" not in exploded.model_content

    # Oversized output rejected
    big_out = await executor.execute(
        ToolCallRequest(name="large_output_tool", arguments={}),
        allowed_tools=frozenset({"large_output_tool"}),
    )
    assert big_out.status == "failed"
    assert big_out.error_code == "output_too_large"


async def test_tool_configuration_endpoints_and_ownership(
    test_settings: Settings,
    db_manager: DatabaseManager,
) -> None:
    app = create_app(settings=test_settings)
    await app.state.db.dispose()
    app.state.db = db_manager

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
        assert (await c.get("/api/v1/tools")).status_code == 401

        await c.post(
            "/api/v1/auth/register", json={"email": "t1@example.com", "password": "StrongPass123!"}
        )
        await c.post(
            "/api/v1/auth/register", json={"email": "t2@example.com", "password": "StrongPass123!"}
        )
        t1 = (
            await c.post(
                "/api/v1/auth/login", json={"email": "t1@example.com", "password": "StrongPass123!"}
            )
        ).json()["access_token"]
        t2 = (
            await c.post(
                "/api/v1/auth/login", json={"email": "t2@example.com", "password": "StrongPass123!"}
            )
        ).json()["access_token"]
        h1 = {"Authorization": f"Bearer {t1}"}
        h2 = {"Authorization": f"Bearer {t2}"}

        tools_list = await c.get("/api/v1/tools", headers=h1)
        assert tools_list.status_code == 200
        assert [t["name"] for t in tools_list.json()["items"]] == ["calculator", "current_datetime"]

        agent = (
            await c.post(
                "/api/v1/agents",
                headers=h1,
                json={
                    "name": "Tool Agent",
                    "system_prompt": "Use tools safely.",
                    "provider": "ollama",
                    "model_name": "phi3:mini",
                    "temperature": 0.2,
                    "max_tokens": 256,
                },
            )
        ).json()
        aid = agent["id"]

        # Defaults to disabled
        initial = await c.get(f"/api/v1/agents/{aid}/tools", headers=h1)
        assert initial.status_code == 200
        assert all(item["enabled"] is False for item in initial.json()["items"])

        # Enable calculator
        updated = await c.put(
            f"/api/v1/agents/{aid}/tools",
            headers=h1,
            json={"bindings": [{"tool_name": "calculator", "enabled": True}]},
        )
        assert updated.status_code == 200
        states = {i["name"]: i["enabled"] for i in updated.json()["items"]}
        assert states == {"calculator": True, "current_datetime": False}

        # Reject unknown tool binding
        bad_tool = await c.put(
            f"/api/v1/agents/{aid}/tools",
            headers=h1,
            json={"bindings": [{"tool_name": "arbitrary_python", "enabled": True}]},
        )
        assert bad_tool.status_code == 400
        assert bad_tool.json()["error"]["code"] == "unknown_tool"

        # Cross-user access returns 404
        assert (await c.get(f"/api/v1/agents/{aid}/tools", headers=h2)).status_code == 404
        assert (
            await c.put(
                f"/api/v1/agents/{aid}/tools",
                headers=h2,
                json={"bindings": [{"tool_name": "calculator", "enabled": False}]},
            )
        ).status_code == 404
