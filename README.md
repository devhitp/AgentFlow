# AgentFlow

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform for creating, configuring, executing, monitoring, and evaluating intelligent AI agents and multi-agent workflows — powered locally by Ollama and LangGraph.

## Current Development Status

**Sprint 10 — Advanced Agent Evaluation & Benchmarking (Implemented; Pending Final Review & Live PG19 Re-run)**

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
- **Sprint 10:**
  - Evaluation schema (`0009_add_evaluation_and_benchmarking`): datasets, cases, suites, runs, case results, and durable `evaluation_jobs` with composite owner-scoped foreign keys and data-safe downgrade preflight.
  - Deeply immutable configuration and data snapshots (`config_hash`, `data_hash`, UTC-normalized SHA-256) explicitly distinguishing frozen parameters from mutable external references (model weights, KB chunks, memories).
  - 12 safe deterministic evaluators (`exact_match`, `contains`, `not_contains`, `json_valid`, `json_schema`, `tool_selection`, `tool_arguments`, `latency_budget`, `token_budget`, `workflow_status`, `workflow_reliability`, `rag_groundedness_ref`) plus optional prompt-injection-resistant `LLMJudgeEvaluator` with XML data delimiters, strict JSON Schema output, bounded retries, separate judge telemetry, and `self_judged` warnings.
  - Isolated execution via `AgentExecutionService.run_agent_isolated()` (zero rows written to `agent_executions` or `agent_execution_tool_calls`), durable `EvaluationJobQueue` polled by `WorkflowWorker`, bounded case concurrency, regression comparison (`/api/v1/evaluations/compare`), and bounded-cardinality evaluation metrics.
  - Full Next.js App Router UI and 13 HttpOnly cookie BFF routes under `/evaluations` (overview, datasets, dataset detail, suites, new run, run detail with live polling, and regression compare).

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
