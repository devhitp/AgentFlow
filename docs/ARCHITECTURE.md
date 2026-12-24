# AgentFlow — System Architecture

## 1. High-Level Architecture (Sprint 2)

```text
┌────────────────────────────────┐        Same-origin JSON        ┌────────────────────────────────┐
│   Browser (React Client UI)    │   ──────────────────────────►  │  Next.js App Router (BFF)      │
│   /login, /agents, /agents/*   │   ◄──────────────────────────  │  /api/auth/*, /api/agents/*    │
│   No JWT in localStorage       │     HttpOnly Session Cookie    │  Reads/writes cookie server-   │
└────────────────────────────────┘                                │  side; proxies Bearer token    │
                                                                  └───────────────┬────────────────┘
                                                                                  │ HTTP + Bearer JWT
                                                                                  ▼
                                                                  ┌────────────────────────────────┐
                                                                  │  FastAPI Backend               │
                                                                  │  /health                       │
                                                                  │  /api/v1/auth/*                │
                                                                  │  /api/v1/agents/*              │
                                                                  │  Owner-scoped AgentService     │
                                                                  └───────────────┬────────────────┘
                                                                                  │ asyncpg
                                                                                  ▼
                                                                  ┌────────────────────────────────┐
                                                                  │  PostgreSQL                    │
                                                                  │  users (0001) ◄── agents (0002)│
                                                                  └────────────────────────────────┘
```

## 2. Database Schema & Migrations

Migrations live under `backend/alembic/versions/`:
- `0001_create_users_table.py`: Creates `users` (preserved unchanged from Sprint 1).
- `0002_create_agents_table.py`: Creates `agents` with FK `owner_id -> users.id ON DELETE CASCADE`.

### `agents` Table

| Column | Type (PostgreSQL) | Constraints |
| --- | --- | --- |
| `id` | `UUID` | Primary key (`pk_agents`) |
| `owner_id` | `UUID` | Not null, FK `users.id` (`fk_agents_owner_id_users`, `ON DELETE CASCADE`), indexed (`ix_agents_owner_id`) |
| `name` | `VARCHAR(120)` | Not null, `length(trim(name)) > 0` |
| `description` | `TEXT` | Nullable |
| `system_prompt` | `TEXT` | Not null, `length(trim(system_prompt)) > 0` |
| `provider` | `VARCHAR(32)` | Not null, `provider IN ('ollama')` |
| `model_name` | `VARCHAR(120)` | Not null, `length(trim(model_name)) > 0` |
| `temperature` | `DOUBLE PRECISION` | Not null, `0.0 <= temperature <= 2.0` |
| `max_tokens` | `INTEGER` | Not null, `1 <= max_tokens <= 32768` |
| `is_active` | `BOOLEAN` | Not null, server default `true` |
| `created_at` | `TIMESTAMPTZ` | Not null, server default `now()` |
| `updated_at` | `TIMESTAMPTZ` | Not null, server default `now()` |

## 3. Ownership & Authorization Model

Every agent operation passes through:
1. `CurrentUser` dependency (validates JWT signature, algorithm allowlist, `exp`, `iat`, `iss`, `jti`, `sub`, `type == "access"`, and active user lookup).
2. `AgentService` method requiring `owner_id: UUID` explicitly.
3. SQL query filtering `Agent.id == agent_id AND Agent.owner_id == owner_id`.
4. Missing **or** unowned records return the exact same `404` envelope (`{"error":{"code":"agent_not_found","message":"Agent not found"}}`) to prevent ID enumeration.

## 4. Provider Registry (`backend/app/core/providers.py`)

- Initially supports `"ollama"` (`llama3.2`, `qwen2.5-coder`, `mistral`, `deepseek-r1` suggestions).
- No LLM calls are executed in Sprint 2, and Ollama does not need to be running.
- API keys are rejected (`extra="forbid"`) and never stored on agent records.
- Future providers can be added to `SUPPORTED_PROVIDERS` and corresponding runtime adapters without altering CRUD routing.

## 5. Frontend BFF Session Bridge

To keep JWT access tokens out of `localStorage` and inaccessible to client-side JavaScript:
- `POST /api/auth/login` calls FastAPI `POST /api/v1/auth/login`, stores `access_token` in an `HttpOnly`, `SameSite=Lax`, `Secure` (in production, overridable via `COOKIE_SECURE`) cookie named `agentflow_session`, and returns only `{ authenticated: true, expires_in }`.
- `POST /api/auth/logout` clears the cookie.
- `/api/auth/me`, `/api/agents`, and `/api/agents/[id]` read `agentflow_session` server-side and attach `Authorization: Bearer <token>` when proxying to FastAPI. If FastAPI responds `401`, the stale cookie is cleared automatically.
- `src/app/api/agents/[id]/route.ts` validates UUID format before forwarding to the backend.
- `src/lib/api-client.ts` centralizes browser `fetch` calls and error-envelope parsing.

## 6. API Endpoints (Backend)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | Service health check |
| `POST` | `/api/v1/auth/register` | Public | Register a new user (`201`) |
| `POST` | `/api/v1/auth/login` | Public | Authenticate and issue JWT (`200`) |
| `GET` | `/api/v1/auth/me` | Bearer | Return authenticated user profile (`200`) |
| `POST` | `/api/v1/agents` | Bearer | Create an owned agent (`201`) |
| `GET` | `/api/v1/agents` | Bearer | Paginated list of owned agents (`limit` 1–100, `offset` >= 0) (`200`) |
| `GET` | `/api/v1/agents/{agent_id}` | Bearer | Retrieve an owned agent (`200` / `404`) |
| `PATCH` | `/api/v1/agents/{agent_id}` | Bearer | Partially update an owned agent (`200` / `404`) |
| `DELETE` | `/api/v1/agents/{agent_id}` | Bearer | Delete an owned agent (`204` / `404`) |
