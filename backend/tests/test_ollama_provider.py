"""Tests for OllamaClient and OllamaProvider using httpx.MockTransport."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.providers.base import (
    ChatGenerationRequest,
    ChatMessage,
    ProviderModelNotFoundError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderToolsNotSupportedError,
    ProviderUnavailableError,
)
from app.providers.ollama import OllamaClient, OllamaProvider
from app.tools.schemas import ToolCallRequest, ToolDefinition
from tests.conftest import TEST_JWT_SECRET


def _make_provider(handler) -> OllamaProvider:
    transport = httpx.MockTransport(handler)
    client = OllamaClient(
        base_url="http://127.0.0.1:11434",
        timeout_seconds=10.0,
        connect_timeout_seconds=2.0,
        transport=transport,
    )
    return OllamaProvider(client)


async def test_check_health_connected_and_version_parsing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/api/version"
        return httpx.Response(200, json={"version": "0.12.3"})

    provider = _make_provider(handler)
    try:
        status = await provider.check_health()
        assert status.provider == "ollama"
        assert status.status == "connected"
        assert status.version == "0.12.3"
    finally:
        await provider.close()


async def test_check_health_disconnected_when_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    provider = _make_provider(handler)
    try:
        status = await provider.check_health()
        assert status.provider == "ollama"
        assert status.status == "disconnected"
        assert status.version is None
    finally:
        await provider.close()


async def test_list_models_parses_tags_and_handles_empty_list() -> None:
    def populated_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "phi3:mini",
                        "model": "phi3:mini",
                        "size": 2176178913,
                        "modified_at": "2026-08-29T18:06:01Z",
                    },
                    {
                        "name": "llama3.2:latest",
                        "size": 1000,
                    },
                ]
            },
        )

    provider = _make_provider(populated_handler)
    try:
        models = await provider.list_models()
        assert len(models) == 2
        assert models[0].name == "phi3:mini"
        assert models[0].tag == "mini"
        assert models[0].size_bytes == 2176178913
        assert models[0].modified_at is not None
        assert await provider.is_model_available("phi3:mini") is True
        assert await provider.is_model_available("llama3.2") is True
        assert await provider.is_model_available("missing-model") is False
    finally:
        await provider.close()

    empty_provider = _make_provider(lambda _req: httpx.Response(200, json={"models": []}))
    try:
        assert await empty_provider.list_models() == []
    finally:
        await empty_provider.close()


async def test_generate_chat_sends_documented_payload_and_parses_metadata() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/chat"
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "model": "phi3:mini",
                "message": {"role": "assistant", "content": "Hello from Ollama."},
                "done": True,
                "total_duration": 1_250_000_000,
                "prompt_eval_count": 18,
                "eval_count": 6,
            },
        )

    provider = _make_provider(handler)
    try:
        result = await provider.generate_chat(
            ChatGenerationRequest(
                model="phi3:mini",
                system_prompt="You are concise.",
                user_message="Say hello.",
                temperature=0.3,
                max_tokens=128,
            )
        )
        assert captured == {
            "model": "phi3:mini",
            "messages": [
                {"role": "system", "content": "You are concise."},
                {"role": "user", "content": "Say hello."},
            ],
            "stream": False,
            "options": {"temperature": 0.3, "num_predict": 128},
        }
        assert result.response == "Hello from Ollama."
        assert result.model_name == "phi3:mini"
        assert result.prompt_tokens == 18
        assert result.completion_tokens == 6
        assert result.total_duration_ms == 1250
    finally:
        await provider.close()


async def test_provider_handles_timeout_http_error_404_and_malformed_json() -> None:
    # Timeout
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    timeout_provider = _make_provider(timeout_handler)
    try:
        with pytest.raises(ProviderTimeoutError):
            await timeout_provider.list_models()
    finally:
        await timeout_provider.close()

    # Unreachable
    def unreachable_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    unreachable_provider = _make_provider(unreachable_handler)
    try:
        with pytest.raises(ProviderUnavailableError):
            await unreachable_provider.list_models()
    finally:
        await unreachable_provider.close()

    # HTTP 500 error
    error_provider = _make_provider(lambda _req: httpx.Response(500, json={"error": "boom"}))
    try:
        with pytest.raises(ProviderResponseError, match="HTTP 500"):
            await error_provider.list_models()
    finally:
        await error_provider.close()

    # Model not found (404 on /api/chat)
    not_found_provider = _make_provider(
        lambda _req: httpx.Response(404, json={"error": "model not found"})
    )
    try:
        with pytest.raises(ProviderModelNotFoundError):
            await not_found_provider.generate_chat(
                ChatGenerationRequest(
                    model="missing",
                    system_prompt="sys",
                    user_message="hi",
                    temperature=0.5,
                    max_tokens=64,
                )
            )
    finally:
        await not_found_provider.close()

    # Malformed chat response (missing assistant role / invalid JSON)
    bad_json_provider = _make_provider(lambda _req: httpx.Response(200, text="not-json"))
    try:
        with pytest.raises(ProviderResponseError):
            await bad_json_provider.list_models()
    finally:
        await bad_json_provider.close()

    bad_role_provider = _make_provider(
        lambda _req: httpx.Response(
            200,
            json={"model": "phi3:mini", "message": {"role": "user", "content": "oops"}},
        )
    )
    try:
        with pytest.raises(ProviderResponseError):
            await bad_role_provider.generate_chat(
                ChatGenerationRequest(
                    model="phi3:mini",
                    system_prompt="sys",
                    user_message="hi",
                    temperature=0.5,
                    max_tokens=64,
                )
            )
    finally:
        await bad_role_provider.close()


def test_ollama_base_url_validation_rejects_unsafe_values() -> None:
    base = {
        "environment": "test",
        "database_url": "sqlite+aiosqlite:///:memory:",
        "jwt_secret_key": TEST_JWT_SECRET,
    }
    for invalid_url in (
        "ftp://127.0.0.1:11434",
        "http://user:pass@127.0.0.1:11434",
        "http://127.0.0.1:11434?redirect=1",
        "http://127.0.0.1:11434#frag",
    ):
        with pytest.raises(ValidationError):
            Settings(ollama_base_url=invalid_url, **base)


async def test_ollama_tool_request_response_and_malformed_tool_calls() -> None:
    captured_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content))
        if len(captured_payloads) == 1:
            return httpx.Response(
                200,
                json={
                    "model": "qwen2.5:3b",
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "function": {
                                    "name": "calculator",
                                    "arguments": {"expression": "8 * 9"},
                                },
                            }
                        ],
                    },
                    "done": True,
                },
            )
        return httpx.Response(
            200,
            json={
                "model": "qwen2.5:3b",
                "message": {
                    "role": "assistant",
                    "content": "I mentioned calculator in plain text, no call needed.",
                },
                "done": True,
            },
        )

    tool_def = ToolDefinition(
        name="calculator",
        description="Evaluate math.",
        input_schema={"type": "object", "properties": {"expression": {"type": "string"}}},
        permission="read_only",
        timeout_seconds=2.0,
    )

    provider = _make_provider(handler)
    try:
        r1 = await provider.generate_chat(
            ChatGenerationRequest(
                model="qwen2.5:3b",
                temperature=0.0,
                max_tokens=128,
                messages=(
                    ChatMessage(role="system", content="Use tools."),
                    ChatMessage(role="user", content="8*9?"),
                ),
                tools=(tool_def,),
            )
        )
        assert len(r1.tool_calls) == 1
        assert r1.tool_calls[0].name == "calculator"
        assert r1.tool_calls[0].arguments == {"expression": "8 * 9"}
        assert captured_payloads[0]["tools"] == [
            {
                "type": "function",
                "function": {
                    "name": "calculator",
                    "description": "Evaluate math.",
                    "parameters": tool_def.input_schema,
                },
            }
        ]

        # Round 2 sends assistant tool_calls and tool message result back cleanly
        r2 = await provider.generate_chat(
            ChatGenerationRequest(
                model="qwen2.5:3b",
                temperature=0.0,
                max_tokens=128,
                messages=(
                    ChatMessage(role="system", content="Use tools."),
                    ChatMessage(role="user", content="8*9?"),
                    ChatMessage(
                        role="assistant",
                        content="",
                        tool_calls=(
                            ToolCallRequest(
                                call_id="call_1",
                                name="calculator",
                                arguments={"expression": "8 * 9"},
                            ),
                        ),
                    ),
                    ChatMessage(role="tool", tool_name="calculator", content='{"result":72}'),
                ),
                tools=(tool_def,),
            )
        )
        assert r2.tool_calls == ()
        assert "calculator" in r2.response
        sent_roles = [m["role"] for m in captured_payloads[1]["messages"]]
        assert sent_roles == ["system", "user", "assistant", "tool"]
        assert captured_payloads[1]["messages"][3]["tool_name"] == "calculator"
    finally:
        await provider.close()

    # Malformed tool-call arguments rejected cleanly
    bad_args_provider = _make_provider(
        lambda _req: httpx.Response(
            200,
            json={
                "model": "qwen2.5:3b",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"function": {"name": "calculator", "arguments": "{not-json"}}],
                },
            },
        )
    )
    try:
        with pytest.raises(ProviderResponseError, match="malformed JSON"):
            await bad_args_provider.generate_chat(
                ChatGenerationRequest(model="qwen2.5:3b", system_prompt="s", user_message="u")
            )
    finally:
        await bad_args_provider.close()

    # Empty tool name rejected cleanly
    empty_name_provider = _make_provider(
        lambda _req: httpx.Response(
            200,
            json={
                "model": "qwen2.5:3b",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"function": {"name": "   ", "arguments": {}}}],
                },
            },
        )
    )
    try:
        with pytest.raises(ProviderResponseError, match="empty name"):
            await empty_name_provider.generate_chat(
                ChatGenerationRequest(model="qwen2.5:3b", system_prompt="s", user_message="u")
            )
    finally:
        await empty_name_provider.close()

    # Model without tool-calling support returns actionable ProviderToolsNotSupportedError
    unsupported_tools_provider = _make_provider(
        lambda _req: httpx.Response(
            400,
            json={"error": "registry.ollama.ai/library/phi3:mini does not support tools"},
        )
    )
    try:
        with pytest.raises(ProviderToolsNotSupportedError):
            await unsupported_tools_provider.generate_chat(
                ChatGenerationRequest(
                    model="phi3:mini",
                    system_prompt="s",
                    user_message="u",
                    tools=(tool_def,),
                )
            )
    finally:
        await unsupported_tools_provider.close()
