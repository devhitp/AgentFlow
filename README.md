# AgentFlow

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform for creating, configuring, executing, monitoring, and evaluating intelligent AI agents and multi-agent workflows — powered locally by Ollama and LangGraph.

## Current Development Status

**Sprint 8 — Durable Execution & Human-in-the-Loop (Implemented)**

- **Sprint 0:** Monorepo (`frontend/`, `backend/`, `docs/`), FastAPI factory, `GET /health`, Next.js App Router + Tailwind + shadcn/ui shell.
- **Sprint 1:** SQLAlchemy 2.x async (`asyncpg`), Alembic (`0001_create_users_table`), `User` model, Argon2id hashing, PyJWT access tokens, `/api/v1/auth/*`.
- **Sprint 2:** `Agent` model (`0002_create_agents_table`), owner-scoped CRUD APIs under `/api/v1/agents`, HttpOnly cookie BFF bridge, `/login` & `/agents` UI.
- **Sprint 3:** Provider abstraction (`backend/app/providers/`), native Ollama client, `agent_executions` (`0003`), Playground & execution history.
- **Sprint 4:** Explicit tool registry (`calculator`, `current_datetime`), `agent_tool_bindings` & `agent_execution_tool_calls` (`0004`), bounded multi-round tool orchestration, Authorized Tools UI.
- **Sprint 5:** Real `LangGraph` `StateGraph` orchestration engine (`backend/app/workflows/`), safe DAG validation, conditional routing DSL, prompt templates, step-by-step persistence (`0005`), `/workflows` UI.
- **Sprint 6:** Embedding provider abstraction (`POST /api/embed`), PostgreSQL + `pgvector` schema & HNSW index (`0006`), safe PDF/TXT/Markdown extraction & chunking, explicit persistent agent memory, RAG source citations.
- **Sprint 7:** Production visual workflow builder (`@xyflow/react`) with custom nodes, lossless bidirectional serialization, DAG pre-validation, bounded undo/redo, and visual execution trace (`0e57358`).
- **Sprint 8:**
  - Asynchronous workflow submission (`POST /api/v1/workflows/{id}/run` returns **`202 Accepted`** with `checkpoint_thread_id` and `Idempotency-Key` support) backed by an atomic execution + queue job transaction.
  - Database-backed durable queue (`workflow_execution_jobs`) with PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED` claiming, worker leases, heartbeats, expired-lease crash recovery, bounded exponential backoff, and non-retryable error classification.
  - Independent background worker process (`python -m app.worker`) supporting concurrency limits, periodic lease renewal, graceful `SIGINT`/`SIGTERM` shutdown, and `--once` execution.
  - Persistent SQLAlchemy-backed LangGraph checkpointer (`AsyncSQLAlchemyCheckpointSaver`) storing serialized checkpoints & pending writes (`langgraph_checkpoints`, `langgraph_checkpoint_writes`) scoped strictly by execution `thread_id`.
  - First-class `approval` node powered by real LangGraph `interrupt()` / `Command(resume=...)`, persisting `workflow_execution_approvals` and releasing the worker slot while awaiting human review.
  - Cooperative cancellation (`POST /api/v1/workflow-executions/{id}/cancel`) across `queued`, `awaiting_approval`, and `running` (`cancel_requested`) executions.
  - Frontend updates: `Approval` node in the visual editor palette & inspector, `/approvals` inbox with confirmation dialogs, execution status polling, and cancel/review controls.

> **Worker requirement:** Queued workflow executions require running the independent worker process alongside the API:
> `cd backend && python -m app.worker`

> **PostgreSQL & SQLite notes:** Offline PostgreSQL DDL is verified for `0001`–`0007`; live PostgreSQL verification (including concurrent `FOR UPDATE SKIP LOCKED` claims, `pgvector` HNSW search, and PostgreSQL checkpoint persistence) remains pending because PostgreSQL is not installed locally. SQLite is supported for local development and deterministic tests only.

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
