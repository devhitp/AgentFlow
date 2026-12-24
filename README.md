# AgentFlow

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform for creating, configuring, executing, monitoring, and evaluating intelligent AI agents and multi-agent workflows — powered locally by Ollama and LangGraph.

## Current Development Status

**Sprint 9 — PostgreSQL Production Hardening & Observability (Implemented; Live PG Verification Pending)**

- **Sprint 0:** Monorepo (`frontend/`, `backend/`, `docs/`), FastAPI factory, `GET /health`, Next.js App Router + Tailwind + shadcn/ui shell.
- **Sprint 1:** SQLAlchemy 2.x async (`asyncpg`), Alembic (`0001_create_users_table`), `User` model, Argon2id hashing, PyJWT access tokens, `/api/v1/auth/*`.
- **Sprint 2:** `Agent` model (`0002_create_agents_table`), owner-scoped CRUD APIs under `/api/v1/agents`, HttpOnly cookie BFF bridge, `/login` & `/agents` UI.
- **Sprint 3:** Provider abstraction (`backend/app/providers/`), native Ollama client, `agent_executions` (`0003`), Playground & execution history.
- **Sprint 4:** Explicit tool registry (`calculator`, `current_datetime`), `agent_tool_bindings` & `agent_execution_tool_calls` (`0004`), bounded multi-round tool orchestration, Authorized Tools UI.
- **Sprint 5:** Real `LangGraph` `StateGraph` orchestration engine (`backend/app/workflows/`), safe DAG validation, conditional routing DSL, prompt templates, step-by-step persistence (`0005`), `/workflows` UI.
- **Sprint 6:** Embedding provider abstraction (`POST /api/embed`), PostgreSQL + `pgvector` schema & HNSW index (`0006`), safe PDF/TXT/Markdown extraction & chunking, explicit persistent agent memory, RAG source citations.
- **Sprint 7:** Production visual workflow builder (`@xyflow/react`) with custom nodes, lossless bidirectional serialization, DAG pre-validation, bounded undo/redo, and visual execution trace (`0e57358`).
- **Sprint 8:** Async `202 Accepted` enqueue with `Idempotency-Key`, DB-backed durable queue (`workflow_execution_jobs`), independent worker (`python -m app.worker`), `AsyncSQLAlchemyCheckpointSaver`, `approval` interrupt/resume, cooperative cancel, `/approvals` inbox (`0007`, `3658099`).
- **Sprint 9:**
  - Hardened `DatabaseManager` pooling (`pool_pre_ping`, `pool_size`, `max_overflow`, `pool_timeout`, `pool_recycle`, PostgreSQL `connect_args` timeout) plus `ping()`, `check_schema()`, `check_pgvector()`, and `pool_status()`.
  - Structured JSON/console logging (`backend/app/core/logging.py`) with `ContextVar` correlation IDs (`request_id`, `execution_id`, `workflow_id`, `job_id`, `worker_id`, `agent_id`, `user_id`), sensitive-data redaction, and `RequestContextMiddleware` validating/returning `X-Request-ID`.
  - Bounded-cardinality `MetricsRegistry` exposing JSON and Prometheus exposition format (`/api/v1/operations/metrics?format=prometheus`, admin-only, zero unbounded ID labels).
  - Separated liveness (`/health`, `/api/v1/health`) from readiness (`/ready`, `/api/v1/ready`); Ollama or worker outages report `degraded` without failing API readiness.
  - Persistent `workflow_execution_events`, `worker_heartbeats`, and `users.is_admin` (`0008_add_observability_tables`) with retention cleanup and fail-closed admin authorization (`is_admin` or `AGENTFLOW_ADMIN_EMAILS`).
  - Frontend `/operations` dashboard polling `/api/ready` and `/api/operations/overview` with owner-scoped analytics, recent events, failures, and admin-only worker/global queue views.
  - Dedicated `@pytest.mark.postgres` integration suite (`backend/tests/test_postgres_integration.py`) covering live migrations, concurrent `FOR UPDATE SKIP LOCKED`, checkpoint restart recovery, approval concurrency, and `pgvector` cosine retrieval.

> **Worker requirement:** Queued workflow executions require running the independent worker process alongside the API:
> `cd backend && python -m app.worker`

> **Production readiness notice:** Offline PostgreSQL DDL is verified for `0001`–`0008`, and unit/API tests pass on isolated SQLite. However, **live PostgreSQL verification remains pending/blocked** because PostgreSQL (and `pgvector`) is not installed locally. Do not treat SQLite tests as proof of PostgreSQL locking, `pgvector` HNSW search, or production readiness.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui, React Flow (`@xyflow/react`), Lucide Icons, HttpOnly BFF route handlers |
| Backend | Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2.x Async, asyncpg, pgvector, pypdf, python-multipart, Alembic, LangGraph 1.3, httpx, PyJWT, argon2-cffi, Uvicorn |
| Local LLM | Ollama native HTTP API (`http://127.0.0.1:11434`) |
| Testing & QA | Pytest, pytest-asyncio, httpx2, aiosqlite (isolated fallback), Ruff, ESLint, TypeScript |
| Database | PostgreSQL (DDL verified offline; live verification pending) |

## Quick Start

1. Copy `.env.example` to `.env`, configure `AGENTFLOW_DATABASE_URL`, generate a >= 32-char `AGENTFLOW_JWT_SECRET_KEY`, and check `AGENTFLOW_OLLAMA_BASE_URL`.
2. Start Ollama (models are never downloaded automatically).
3. Apply migrations in `backend/`: `alembic upgrade head`.
4. Start backend: `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
5. Start durable workflow worker (separate terminal, in `backend/`): `python -m app.worker`.
6. Start frontend: `cd frontend && npm install && npm run dev`.
7. Sign in at `http://localhost:3000/login`, create agents at `/agents`, manage documents at `/knowledge`, build/run workflows at `/workflows`, and review paused checkpoints at `/approvals`.

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full documentation.
