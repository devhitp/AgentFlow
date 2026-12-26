# AgentFlow

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform for creating, configuring, executing, monitoring, and evaluating intelligent AI agents and multi-agent workflows — powered locally by Ollama and LangGraph.

## Current Development Status

**Sprint 11 — Production Readiness, Reliability & Engineering Excellence (Implemented; Pending Final Review & Live PG19 Re-run)**

- **Sprint 0:** Monorepo (`frontend/`, `backend/`, `docs/`), FastAPI factory, `GET /health`, Next.js App Router + Tailwind + shadcn/ui shell.
- **Sprint 1:** SQLAlchemy 2.x async (`asyncpg`), Alembic (`0001_create_users_table`), `User` model, Argon2id hashing, PyJWT access tokens, `/api/v1/auth/*`.
- **Sprint 2:** `Agent` model (`0002_create_agents_table`), owner-scoped CRUD APIs under `/api/v1/agents`, HttpOnly cookie BFF bridge, `/login` & `/agents` UI.
- **Sprint 3:** Provider abstraction (`backend/app/providers/`), native Ollama client, `agent_executions` (`0003`), Playground & execution history.
- **Sprint 4:** Explicit tool registry (`calculator`, `current_datetime`), `agent_tool_bindings` & `agent_execution_tool_calls` (`0004`), bounded multi-round tool orchestration, Authorized Tools UI.
- **Sprint 5:** Real `LangGraph` `StateGraph` orchestration engine (`backend/app/workflows/`), safe DAG validation, conditional routing DSL, prompt templates, step-by-step persistence (`0005`), `/workflows` UI.
- **Sprint 6:** Embedding provider abstraction (`POST /api/embed`), PostgreSQL + `pgvector` schema & HNSW index (`0006`), safe PDF/TXT/Markdown extraction & chunking, explicit persistent agent memory, RAG source citations.
- **Sprint 7:** Production visual workflow builder (`@xyflow/react`) with custom nodes, lossless bidirectional serialization, DAG pre-validation, bounded undo/redo, and visual execution trace (`0e57358`).
- **Sprint 8:** Async `202 Accepted` enqueue with `Idempotency-Key`, DB-backed durable queue (`workflow_execution_jobs`), independent worker (`python -m app.worker`), `AsyncSQLAlchemyCheckpointSaver`, `approval` interrupt/resume, cooperative cancel, `/approvals` inbox (`0007`, `3658099`).
- **Sprint 9:** Hardened DB pool & readiness (`/ready`), structured JSON/console logging with `X-Request-ID`, bounded metrics + Prometheus, `workflow_execution_events`, `worker_heartbeats`, `users.is_admin` (`0008`), `/operations` dashboard, live PostgreSQL 19 integration verification (`5/5` passed, `2c2e724`).
- **Sprint 10:** Evaluation schema (`0009`), deeply immutable config/data snapshots, 12 safe deterministic evaluators + prompt-injection-resistant Ollama judge, isolated `run_agent_isolated()` execution, durable `evaluation_jobs`, regression comparison, 13 BFF routes, `/evaluations` UI (`3ee63f3`).
- **Sprint 11:**
  - Hardened remaining evaluation reliability (`F-04`–`F-10`): aligned `judge_max_tokens` (`64..4096`) and strict non-coercing judge JSON parsing; consistent job/worker cancellation telemetry; enum-constrained `status` query filters and server-side self-comparison guard (`400 self_comparison_not_allowed`); non-terminal comparison warnings; per-case evaluator exception isolation (`evaluator_runtime_error`); idempotency-key retention on network/`5xx` retries; accurate `Avg Pass Rate` scope labels; stable polling effect and deep-link loading on `/evaluations/compare`.
  - Backend reliability: PostgreSQL `FOR UPDATE SKIP LOCKED` and conditional SQLite `UPDATE` in `WorkflowJobQueue.recover_expired_leases()`.
  - Observability: explicit `metrics_scope: "process_local"` label on in-memory metrics, `agentflow_provider_latency_ms_avg` Prometheus gauge, worker lease-recovery/retry counter wiring, and cross-process DB-backed `evaluation_db` summary inside `/api/v1/operations/metrics`.

> **Worker requirement:** Queued workflow executions **and** evaluation runs require running the independent worker process alongside the API:
> `cd backend && python -m app.worker`

> **Sprint 10 scope notes:** Unbounded Python `regex_match` evaluation (ReDoS risk) and isolated workflow evaluation execution (`400 workflow_eval_unsupported`) are intentionally deferred and documented rather than simulated. Live PostgreSQL 19 integration coverage consists of `8` `@pytest.mark.postgres` tests (including concurrent `evaluation_jobs` claiming and lease recovery) executed in a shell with `AGENTFLOW_TEST_DATABASE_URL` targeting `agentflow_test`.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui, React Flow (`@xyflow/react`), Lucide Icons, HttpOnly BFF route handlers |
| Backend | Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2.x Async, asyncpg, pgvector, pypdf, python-multipart, Alembic, LangGraph 1.3, httpx, PyJWT, argon2-cffi, Uvicorn |
| Local LLM | Ollama native HTTP API (`http://127.0.0.1:11434`) |
| Testing & QA | Pytest, pytest-asyncio, httpx2, aiosqlite (isolated unit/API tests), Ruff, ESLint, TypeScript |
| Database | PostgreSQL 19 + pgvector (migrations `0001`–`0009` and `8/8` live integration tests verified against `agentflow_test`) |

## Quick Start

1. Copy `.env.example` to `.env`, configure `AGENTFLOW_DATABASE_URL`, generate a >= 32-char `AGENTFLOW_JWT_SECRET_KEY`, and check `AGENTFLOW_OLLAMA_BASE_URL`.
2. Start Ollama (models are never downloaded automatically).
3. Apply migrations in `backend/`: `alembic upgrade head`.
4. Start backend: `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
5. Start durable workflow worker (separate terminal, in `backend/`): `python -m app.worker`.
6. Start frontend: `cd frontend && npm install && npm run dev`.
7. Sign in at `http://localhost:3000/login`, create agents at `/agents`, manage documents at `/knowledge`, build/run workflows at `/workflows`, review paused checkpoints at `/approvals`, run benchmarks at `/evaluations`, and monitor runtime health at `/operations`.

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full documentation.
