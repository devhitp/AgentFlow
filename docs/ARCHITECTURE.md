# AgentFlow — System Architecture

## 1. High-Level Architecture (Sprint 4)

```text
┌──────────────────────────────┐   Same-origin JSON   ┌──────────────────────────────┐
│  Browser (UI & Playground)   │ ───────────────────► │  Next.js App Router (BFF)    │
│  /login, /agents/[id],       │ ◄─────────────────── │  /api/auth/*, /api/agents/*  │
│  /agents/[id]/playground     │  HttpOnly Cookie     │  /api/tools, /api/providers/*│
└──────────────────────────────┘                      │  /api/executions/*           │
                                                      └──────────────┬───────────────┘
                                                                     │ Bearer JWT
                                                                     ▼
                                                      ┌──────────────────────────────┐
                                                      │  FastAPI Backend             │
                                                      │  AgentExecutionService       │
                                                      │   ├── ToolBindingService     │
                                                      │   ├── ToolRegistry           │
                                                      │   ├── ToolExecutor (bounded) │
                                                      │   └── ModelProvider (Ollama) │
                                                      └──────┬───────────────┬───────┘
                                                             │ asyncpg       │ httpx (reused pool)
                                                             ▼               ▼
                                              ┌──────────────────┐   ┌──────────────────┐
                                              │  PostgreSQL      │   │  Ollama API      │
                                              │  users (0001)    │   │  /api/version    │
                                              │  agents (0002)   │   │  /api/tags       │
                                              │  agent_executions│   │  /api/chat       │
                                              │  tool_bindings   │   │  (tools / calls) │
                                              │  exec_tool_calls │   └──────────────────┘
                                              └──────────────────┘
```

## 2. Tool Architecture (`backend/app/tools/`)

- `schemas.py`: `ToolDefinition`, `ToolCallRequest`, `ToolExecutionResult`, `ToolPermission`, `ToolCallStatus`.
- `base.py`: `Tool` Protocol and `build_tool_definition()`.
- `registry.py`: `ToolRegistry` enforcing unique tool names, deterministic listing, and explicit registration via `create_default_registry()` (zero dynamic imports).
- `builtin/calculator.py`: Safe `ast.parse(..., mode="eval")` arithmetic evaluator supporting `+`, `-`, `*`, `/`, `%`, unary `+`/`-`, and parentheses. Enforces max length (`200`), max AST nodes (`64`), finite numeric bounds (`1e15`), and rejects division/modulo by zero and unsupported syntax. No `eval`/`exec`.
- `builtin/datetime_tool.py`: Returns current server UTC date/time (`utc_iso`, `timezone: "UTC"`, `date`, `time`).
- `executor.py`: `ToolExecutor` validates (1) registry membership, (2) agent allowlist permission, (3) argument byte size, (4) strict Pydantic schema (`extra="forbid"`), (5) bounded `asyncio.wait_for` execution timeout, (6) sanitized error handling, and (7) output byte size.

## 3. Persistence & Migrations

Migration `0004_add_agent_tools_and_tool_calls.py` chains from `0003_create_agent_executions_table`:

### `agent_tool_bindings`
- `id` (`UUID`, PK)
- `agent_id` (`UUID`, FK `agents.id ON DELETE CASCADE`, indexed)
- `tool_name` (`VARCHAR(64)`, not null, `length(trim(tool_name)) > 0`)
- `enabled` (`BOOLEAN`, not null, server default `true`)
- `created_at`, `updated_at` (`TIMESTAMPTZ`)
- Unique constraint: `uq_agent_tool_bindings_agent_tool (agent_id, tool_name)`

### `agent_execution_tool_calls`
- `id` (`UUID`, PK)
- `execution_id` (`UUID`, FK `agent_executions.id ON DELETE CASCADE`, indexed)
- `agent_id` (`UUID`, FK `agents.id ON DELETE CASCADE`, indexed)
- `owner_id` (`UUID`, FK `users.id ON DELETE CASCADE`, indexed)
- `round_number` (`INTEGER`, `>= 1`), `sequence_number` (`INTEGER`, `>= 1`)
- `tool_name` (`VARCHAR(64)`, not null)
- `arguments_json` (`TEXT`, not null, bounded JSON)
- `status` (`VARCHAR(20)`, `succeeded` / `failed`)
- `output_json` (`TEXT`, nullable, bounded JSON)
- `error_code` (`VARCHAR(64)`), `error_message` (`VARCHAR(500)`)
- `duration_ms` (`INTEGER`, `>= 0`)
- `created_at` (`TIMESTAMPTZ`)
- Composite index: `ix_agent_exec_tool_calls_exec_seq (execution_id, sequence_number)`

## 4. Tool-Call Orchestration Lifecycle

`AgentExecutionService.run_agent`:
1. Verify agent ownership (`404`), active status (`400`), supported provider (`400`), and installed model (`400`).
2. Load explicitly enabled tool names from `agent_tool_bindings` intersected with `ToolRegistry`.
3. Create `AgentExecution` (`pending` → `running`).
4. For `round_number` in `1..AGENTFLOW_TOOL_MAX_ROUNDS`:
   - Enforce conversation context size (`AGENTFLOW_TOOL_MAX_CONTEXT_BYTES`).
   - Send messages + enabled tool definitions (omitted if empty) to the provider.
   - Accumulate token and duration metrics.
   - If `tool_calls` is empty: mark execution `succeeded`, commit, and return.
   - Enforce `AGENTFLOW_TOOL_MAX_CALLS_PER_EXECUTION`.
   - Append assistant message containing `tool_calls`.
   - Execute each call via `ToolExecutor`, persist `AgentExecutionToolCall` immediately, and append `role="tool"` JSON result message.
5. If rounds are exhausted without a final response, fail cleanly with `tool_round_limit_exceeded`.
6. Any `AppError`, `ProviderError`, `CancelledError`, or unexpected error marks the execution `failed` with sanitized error metadata (never left stuck in `running`).

## 5. Server-Enforced Safety Limits

| Env Variable | Default | Purpose |
| --- | --- | --- |
| `AGENTFLOW_TOOL_MAX_ROUNDS` | `5` | Max provider round-trips with tool calls |
| `AGENTFLOW_TOOL_MAX_CALLS_PER_EXECUTION` | `10` | Max individual tool invocations per run |
| `AGENTFLOW_TOOL_DEFAULT_TIMEOUT_SECONDS` | `5.0` | Upper bound on per-tool timeout |
| `AGENTFLOW_TOOL_MAX_ARGUMENT_BYTES` | `8192` | Max serialized argument payload size |
| `AGENTFLOW_TOOL_MAX_OUTPUT_BYTES` | `8192` | Max serialized tool output size |
| `AGENTFLOW_TOOL_MAX_CONTEXT_BYTES` | `32768` | Max conversation payload sent per round |

## 6. API Endpoints

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | Service health check |
| `POST` | `/api/v1/auth/{register,login}` | Public | Registration & JWT login |
| `GET` | `/api/v1/auth/me` | Bearer | Current user profile |
| `POST/GET` | `/api/v1/agents` | Bearer | Create / list owned agents |
| `GET/PATCH/DELETE` | `/api/v1/agents/{agent_id}` | Bearer | Read / update / delete owned agent |
| `GET` | `/api/v1/tools` | Bearer | List registered tools & schemas |
| `GET` | `/api/v1/agents/{agent_id}/tools` | Bearer | List tool bindings for owned agent |
| `PUT` | `/api/v1/agents/{agent_id}/tools` | Bearer | Update tool bindings for owned agent |
| `GET` | `/api/v1/providers/ollama/{status,models}` | Bearer | Ollama status & installed models |
| `POST` | `/api/v1/agents/{agent_id}/run` | Bearer | Run agent with bounded tool orchestration |
| `GET` | `/api/v1/agents/{agent_id}/executions` | Bearer | Paginated execution history with `tool_calls` |
| `GET` | `/api/v1/executions/{execution_id}` | Bearer | Single execution with `tool_calls` |

## 7. Security Limitations & Model Compatibility
- Tool calling depends on the underlying LLM supporting native structured `tool_calls`. Plain-text mentions of a tool name are never treated as tool calls.
- Locally installed `phi3:mini` and `moondream:latest` only advertise `completion` (and `vision`), not `tools`.
- No sandboxed code execution, shell access, or outbound HTTP tools exist in Sprint 4.
