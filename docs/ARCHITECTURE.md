# AgentFlow — System Architecture

## 1. High-Level Architecture (Sprint 1)

```text
┌─────────────────────────────┐         HTTP / JSON         ┌─────────────────────────────┐
│   AgentFlow Frontend        │  ───────────────────────►   │   AgentFlow Backend         │
│   Next.js (App Router)      │     (planned integration)   │   FastAPI + Pydantic        │
│   TypeScript + Tailwind     │  ◄───────────────────────   │   PyJWT + Argon2id          │
│   shadcn/ui + Lucide Icons  │                             │   SQLAlchemy 2.x Async      │
└─────────────────────────────┘                             └──────────────┬──────────────┘
                                                                           │ asyncpg
                                                                           ▼
                                                            ┌─────────────────────────────┐
                                                            │         PostgreSQL          │
                                                            │   Alembic migrations        │
                                                            │   users table               │
                                                            └─────────────────────────────┘
```

Each service remains independently installable, testable, and deployable.

## 2. Backend Responsibilities (`backend/`)

The FastAPI backend uses an application-factory pattern (`create_app()` in `app/main.py`) with strict separation of concerns:

| Module | Responsibility |
| --- | --- |
| `app/main.py` | Instantiates FastAPI, wires `DatabaseManager`, manages startup/shutdown `lifespan` (disposes DB pool cleanly), registers CORS, exception handlers, and routers. |
| `app/core/config.py` | Typed `Settings` (`pydantic-settings`) loading `AGENTFLOW_*` env vars. Validates async DB URL scheme, `SecretStr` JWT key length (>= 32 chars), and allowlisted HS algorithms. |
| `app/core/security.py` | OWASP-aligned Argon2id password hashing/verification (with dummy hash equalization and rehash check) and PyJWT access token issue/validation. |
| `app/core/errors.py` | `AppError` (supports HTTP headers such as `WWW-Authenticate: Bearer`) and global JSON handlers. Redacts sensitive fields (e.g., `password`) from 422 validation responses. |
| `app/db/base.py` | Shared SQLAlchemy `DeclarativeBase` with deterministic constraint naming conventions (`pk_`, `uq_`, `ix_`, `ck_`, `fk_`). |
| `app/db/session.py` | `DatabaseManager` encapsulating `AsyncEngine` (`pool_pre_ping=True` on PostgreSQL) and `async_sessionmaker[AsyncSession]` with rollback-on-error and clean close. |
| `app/models/user.py` | `User` ORM model (`id` UUID PK, unique indexed `email`, `hashed_password`, `is_active`, timezone-aware `created_at`/`updated_at`). |
| `app/schemas/` | Pure Pydantic contracts (`UserResponse`, `RegisterRequest`, `LoginRequest`, `TokenResponse`, `HealthResponse`, `ErrorResponse`). |
| `app/services/auth.py` | `AuthService` implementing registration (with `IntegrityError` rollback → `409`), credential verification, and token-to-user resolution. |
| `app/api/deps.py` | Reusable FastAPI dependencies (`DbSession`, `AuthServiceDep`, `CurrentUser`) with `HTTPBearer(auto_error=False)`. |
| `app/api/routes/auth.py` | Thin routes for `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, and `GET /api/v1/auth/me`. |
| `alembic/` | Async migration environment (`env.py`) reading `AGENTFLOW_DATABASE_URL` and versioned schema revisions (`0001_create_users_table.py`). |

## 3. Database Architecture

- **Engine & Driver:** PostgreSQL accessed asynchronously through SQLAlchemy 2.x and `asyncpg`.
- **Lifecycle:** A single `DatabaseManager` is attached to `app.state.db` during `create_app()`. On shutdown, `lifespan` awaits `db_manager.dispose()` to close pooled connections cleanly.
- **Sessions & Transactions:** Every request acquires a scoped `AsyncSession` via `get_db_session`. Unhandled exceptions trigger `await session.rollback()`. Sessions always close via `async with self.session_factory()`.
- **Conflict Handling:** `register_user` performs an upfront normalized-email check **and** catches database-level `IntegrityError` to stay safe under concurrent registrations, rolling back cleanly and returning `409 Conflict`.
- **Schema Portability:** Models use SQLAlchemy 2.x `Uuid(as_uuid=True)` and `DateTime(timezone=True)`, producing native PostgreSQL `UUID` and `TIMESTAMP WITH TIME ZONE` columns in Alembic migrations while allowing isolated SQLite test execution when PostgreSQL is unavailable.

### Initial Schema (`users`)

| Column | Type (PostgreSQL) | Constraints |
| --- | --- | --- |
| `id` | `UUID` | Primary key (`pk_users`) |
| `email` | `VARCHAR(320)` | Not null, unique index (`ix_users_email`) |
| `hashed_password` | `VARCHAR(255)` | Not null (Argon2id PHC string) |
| `is_active` | `BOOLEAN` | Not null, server default `true` |
| `created_at` | `TIMESTAMPTZ` | Not null, server default `now()` |
| `updated_at` | `TIMESTAMPTZ` | Not null, server default `now()` |

## 4. Authentication Flow

### Registration (`POST /api/v1/auth/register`)
1. `RegisterRequest` validates email syntax, normalizes email (trimmed lowercase), and validates password length (8–128 chars).
2. `AuthService.register_user` checks for existing email, hashes password with Argon2id (`time_cost=3`, `memory_cost=65536`, `parallelism=4`), inserts the `User`, and commits.
3. Returns `201 Created` with `UserResponse` (`id`, `email`, `is_active`, `created_at`, `updated_at`). `hashed_password` is excluded at the schema layer.

### Login (`POST /api/v1/auth/login`)
1. `LoginRequest` normalizes email and validates password presence/bounds.
2. `AuthService.authenticate_user` queries by email. If missing, runs dummy Argon2id verification to reduce timing differences before returning a generic `401`.
3. Verifies password with Argon2id and checks `user.is_active`. Any failure returns the identical `401` payload (`Invalid email or password`) with `WWW-Authenticate: Bearer`.
4. If the stored hash needs parameter upgrade, transparently rehashes and commits.
5. Signs a JWT access token containing `sub`, `jti`, `type="access"`, `iss`, `iat`, and `exp`, and returns `{ access_token, token_type: "bearer", expires_in }`.

### Protected Request (`GET /api/v1/auth/me`)
1. `get_current_user` extracts the `Authorization: Bearer <token>` header.
2. `decode_access_token` strictly verifies signature, allowed algorithm (`HS256`/`HS384`/`HS512`), expiration, issuer, required claims, and `type == "access"`.
3. Loads the user by `sub` UUID and ensures the account exists and is active.
4. Returns `UserResponse` or `401 Unauthorized` with `WWW-Authenticate: Bearer`.

### Future Refresh-Token Extension
The JWT payload already includes a unique `jti` (token ID) and an explicit `type` claim (`"access"`). Adding refresh-token rotation in a later sprint only requires:
- A `refresh_tokens` table storing hashed tokens and `jti` / rotation family state.
- Issuing `type="refresh"` tokens (already rejected by access-token routes).
- Adding `/api/v1/auth/refresh` and `/api/v1/auth/logout` endpoints without rewriting `CurrentUser` or `AuthService` core interfaces.

## 5. Security Boundaries

- **Passwords:** Never stored in plaintext, never returned in responses, omitted from `User.__repr__`, and redacted (`[REDACTED]`) from Pydantic 422 validation responses.
- **Secrets:** `AGENTFLOW_JWT_SECRET_KEY` is typed as `SecretStr` and validated to be at least 32 characters; no hardcoded fallback exists.
- **Tokens:** Explicit algorithm allowlist prevents `alg: none` and algorithm confusion attacks; `exp`, `iat`, `iss`, `jti`, `sub`, and `type` are strictly required and validated.
- **Error Envelope:** All exceptions return `{ "error": { "code", "message", "details?" } }`; unexpected exceptions are logged server-side and return a sanitized `500`.
- **Logging:** Passwords, password hashes, bearer headers, and JWT values are never logged.

## 6. Future Orchestration Architecture (Planned)

Subsequent sprints will layer `pgvector` embeddings, agent/workflow registries, LangGraph execution on Redis/Celery workers, Ollama local LLM inference, real-time trace streaming, and evaluation suites onto this foundation.

## 7. Frontend Responsibilities (`frontend/`)

Unchanged from Sprint 0: modular Next.js App Router shell, neutral Tailwind + shadcn/ui components, and honest overview placeholders ready for API integration in subsequent sprints.
