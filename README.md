# AgentFlow

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform for creating, configuring, executing, monitoring, and evaluating intelligent AI agents and multi-agent workflows — powered locally by Ollama and LangGraph.

## Current Development Status

**Sprint 5 — Multi-Agent Orchestration with LangGraph (Implemented)**

- **Sprint 0:** Monorepo (`frontend/`, `backend/`, `docs/`), FastAPI factory, `GET /health`, Next.js App Router + Tailwind + shadcn/ui shell.
- **Sprint 1:** SQLAlchemy 2.x async (`asyncpg`), Alembic (`0001_create_users_table`), `User` model, Argon2id hashing, PyJWT access tokens, `/api/v1/auth/*`.
- **Sprint 2:** `Agent` model (`0002_create_agents_table`), owner-scoped CRUD APIs under `/api/v1/agents`, HttpOnly cookie BFF bridge, `/login` & `/agents` UI.
- **Sprint 3:** Provider abstraction (`backend/app/providers/`), native Ollama client, `agent_executions` (`0003`), Playground & execution history.
- **Sprint 4:** Explicit tool registry (`calculator`, `current_datetime`), `agent_tool_bindings` & `agent_execution_tool_calls` (`0004`), bounded multi-round tool orchestration, Authorized Tools UI.
- **Sprint 5:**
  - Real `LangGraph` `StateGraph` orchestration engine (`langgraph==1.3.6`, async `ainvoke`) under `backend/app/workflows/`.
  - Dedicated `WorkflowValidationService` enforcing DAG invariants (unique keys, single `start`, `end` reachability, no cycles/self-loops, ancestor-safe templates, unambiguous routing priorities).
  - Safe declarative conditional routing DSL (`equals`, `not_equals`, `contains`, `not_empty`, explicit `is_default` fallback) — zero `eval`/`exec`.
  - Safe prompt template resolver supporting only `{{input.message}}` and `{{steps.<node_key>.output}}`.
  - Agent nodes delegate directly to the existing `AgentExecutionService` (preserving ownership, active status, tool allowlists, timeouts, and execution records).
  - Persistent workflow definitions, executions, and step-by-step records (`0005_create_workflows_tables`).
  - Frontend workflow management & execution trace pages: `/workflows`, `/workflows/new`, `/workflows/[id]`, `/workflows/[id]/run`, `/workflows/[id]/executions/[executionId]`.

> **Checkpointing note:** Sprint 5 persists workflow definitions, executions, and each completed step immediately via SQLAlchemy. It does **not** claim durable process-crash resume; a persistent LangGraph checkpointer is reserved for a later sprint.

> **PostgreSQL & Ollama notes:** Offline PostgreSQL DDL is verified for `0001`–`0005`; live PostgreSQL verification remains pending. Locally installed `phi3:mini` supports normal chat inference; live model-initiated tool calling requires pulling a tool-capable Ollama model such as `qwen2.5:3b` or `llama3.2`.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui, Lucide Icons, HttpOnly BFF route handlers |
| Backend | Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2.x Async, asyncpg, Alembic, LangGraph 1.3, httpx, PyJWT, argon2-cffi, Uvicorn |
| Local LLM | Ollama native HTTP API (`http://127.0.0.1:11434`) |
| Testing & QA | Pytest, pytest-asyncio, httpx2, aiosqlite (isolated fallback), Ruff, ESLint, TypeScript |
| Database | PostgreSQL (DDL verified offline; live verification pending) |

## Quick Start

1. Copy `.env.example` to `.env`, configure `AGENTFLOW_DATABASE_URL`, generate a >= 32-char `AGENTFLOW_JWT_SECRET_KEY`, and check `AGENTFLOW_OLLAMA_BASE_URL`.
2. Start Ollama (models are never downloaded automatically).
3. Apply migrations in `backend/`: `alembic upgrade head`.
4. Start backend: `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
5. Start frontend: `cd frontend && npm install && npm run dev`.
6. Sign in at `http://localhost:3000/login`, create agents at `/agents`, then build and run workflows at `/workflows`.

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full documentation.
