# AgentFlow — System Architecture

## 1. High-Level Architecture (Sprint 3)

```text
┌──────────────────────────────┐   Same-origin JSON   ┌──────────────────────────────┐
│  Browser (Playground & UI)   │ ───────────────────► │  Next.js App Router (BFF)    │
│  /login, /agents,            │ ◄─────────────────── │  /api/auth/*, /api/agents/*  │
│  /agents/[id]/playground     │  HttpOnly Cookie     │  /api/providers/ollama/*     │
│  No JWT in localStorage      │                      │  /api/executions/*           │
└──────────────────────────────┘                      └──────────────┬───────────────┘
                                                                     │ Bearer JWT
                                                                     ▼
                                                      ┌──────────────────────────────┐
                                                      │  FastAPI Backend             │
                                                      │  AgentExecutionService       │
                                                      │  ModelProvider (Ollama)      │
                                                      └──────┬───────────────┬───────┘
                                                             │ asyncpg       │ httpx (reused pool)
                                                             ▼               ▼
                                              ┌──────────────────┐   ┌──────────────────┐
                                              │  PostgreSQL      │   │  Ollama API      │
                                              │  users (0001)    │   │  /api/version    │
                                              │  agents (0002)   │   │  /api/tags       │
                                              │  agent_executions│   │  /api/chat       │
                                              └──────────────────┘   └──────────────────┘
```

## 2. Provider Architecture (`backend/app/providers/`)

- `base.py`: `ModelProvider` Protocol, normalized dataclasses (`ProviderStatus`, `InstalledModel`, `ChatGenerationRequest`, `ChatGenerationResult`), and typed exceptions (`ProviderUnavailableError`, `ProviderTimeoutError`, `ProviderModelNotFoundError`, `ProviderResponseError`).
- `ollama/schemas.py`: Strict Pydantic models matching Ollama's native API (`https://docs.ollama.com/api`).
- `ollama/client.py`: `OllamaClient` owning a single reused `httpx.AsyncClient` (`follow_redirects=False`, configurable connect and read timeouts). Closed cleanly during FastAPI `lifespan` shutdown.
- `ollama/provider.py`: `OllamaProvider` implementing `ModelProvider`, splitting tags, matching implicit `:latest` tags, mapping `max_tokens` → `options.num_predict`, converting `total_duration` (ns) → `total_duration_ms` (ms), and never auto-pulling models.

## 3. Execution Lifecycle & Database Schema

Migration `0003_create_agent_executions_table.py` creates `agent_executions` without modifying `0001` or `0002`:

| Column | Type (PostgreSQL) | Notes |
| --- | --- | --- |
| `id` | `UUID` | PK (`pk_agent_executions`) |
| `agent_id` | `UUID` | FK `agents.id ON DELETE CASCADE`, indexed |
| `owner_id` | `UUID` | FK `users.id ON DELETE CASCADE`, indexed |
| `input_message` | `TEXT` | Not null, `length(trim(input_message)) > 0` |
| `output_message` | `TEXT` | Nullable |
| `model_name` | `VARCHAR(120)` | Not null |
| `provider` | `VARCHAR(32)` | Not null |
| `status` | `VARCHAR(20)` | `pending` / `running` / `succeeded` / `failed` |
| `error_code` | `VARCHAR(64)` | Nullable sanitized error code |
| `error_message` | `VARCHAR(500)` | Nullable sanitized error message |
| `prompt_tokens` | `INTEGER` | Nullable, `>= 0` |
| `completion_tokens` | `INTEGER` | Nullable, `>= 0` |
| `total_duration_ms` | `INTEGER` | Nullable, `>= 0` |
| `created_at` | `TIMESTAMPTZ` | Not null, default `now()` |
| `completed_at` | `TIMESTAMPTZ` | Nullable |

Composite index: `ix_agent_executions_owner_agent_created (owner_id, agent_id, created_at)`.

### Execution Flow (`AgentExecutionService.run_agent`)
1. Verify agent ownership (`AgentService.get_agent` → uniform `404`).
2. Verify `agent.is_active` (`400`, `agent_inactive`).
3. Verify provider supported and registered.
4. Verify configured model is installed via `provider.is_model_available` (`400`, `model_not_available`).
5. Insert execution row (`status="pending"`) and commit.
6. Transition to `status="running"` and commit.
7. Invoke `provider.generate_chat` with bounded timeout (no uncontrolled retries).
8. On success: persist `output_message`, token/duration metadata, `status="succeeded"`, `completed_at`.
9. On `ProviderError`, `CancelledError`, or unexpected error: persist `status="failed"`, sanitized `error_code`/`error_message`, `completed_at`, and re-raise sanitized `AppError` (never leaving rows stuck in `running`).

## 4. API Endpoints

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | Service health check |
| `POST` | `/api/v1/auth/{register,login}` | Public | Account registration & JWT login |
| `GET` | `/api/v1/auth/me` | Bearer | Authenticated user profile |
| `POST/GET` | `/api/v1/agents` | Bearer | Create / paginated list of owned agents |
| `GET/PATCH/DELETE` | `/api/v1/agents/{agent_id}` | Bearer | Retrieve / update / delete owned agent |
| `GET` | `/api/v1/providers/ollama/status` | Bearer | Ollama connectivity & version |
| `GET` | `/api/v1/providers/ollama/models` | Bearer | Dynamically discovered local models |
| `POST` | `/api/v1/agents/{agent_id}/run` | Bearer | Run owned active agent once |
| `GET` | `/api/v1/agents/{agent_id}/executions` | Bearer | Paginated execution history for owned agent |
| `GET` | `/api/v1/executions/{execution_id}` | Bearer | Single execution owned by current user |

## 5. Security Boundaries
- `AGENTFLOW_OLLAMA_BASE_URL` is strictly validated (`http`/`https`, hostname required, no credentials/query/fragment), never supplied by end users, and never returned in API error payloads.
- HTTP client disables redirects (`follow_redirects=False`).
- Prompts, model responses, tokens, and provider headers are never written to logs.
- All frontend requests flow through Next.js BFF routes using an `HttpOnly` cookie; JWTs never enter `localStorage`/`sessionStorage`.
