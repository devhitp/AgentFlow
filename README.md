# AgentFlow

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform for creating, configuring, executing, monitoring, and evaluating intelligent AI agents and multi-agent workflows — powered locally by Ollama.

## Current Development Status

**Sprint 4 — Tool Calling & Agent Execution Engine (Implemented)**

- **Sprint 0:** Monorepo (`frontend/`, `backend/`, `docs/`), FastAPI factory, `GET /health`, Next.js App Router + Tailwind + shadcn/ui shell.
- **Sprint 1:** SQLAlchemy 2.x async (`asyncpg`), Alembic (`0001_create_users_table`), `User` model, Argon2id hashing, PyJWT access tokens, `/api/v1/auth/*`.
- **Sprint 2:** `Agent` model (`0002_create_agents_table`), owner-scoped CRUD APIs under `/api/v1/agents`, HttpOnly cookie BFF bridge, `/login` & `/agents` UI.
- **Sprint 3:** Modular provider abstraction (`backend/app/providers/`), native Ollama client, `agent_executions` (`0003_create_agent_executions_table`), Playground & execution history.
- **Sprint 4:**
  - Centralized explicit tool registry (`backend/app/tools/`) with zero dynamic imports.
  - Safe built-in read-only tools: `calculator` (AST-based arithmetic, no `eval`/`exec`) and `current_datetime` (UTC ISO-8601).
  - Persistent per-agent tool bindings (`agent_tool_bindings`) and tool-call audit logs (`agent_execution_tool_calls`) via migration `0004_add_agent_tools_and_tool_calls`.
  - Bounded multi-round tool orchestration in `AgentExecutionService` with server-enforced round, call-count, timeout, argument, output, and context limits.
  - Tool-calling extension in `OllamaProvider` (`tools` definitions, strict `tool_calls` parsing, `role="tool"` message forwarding).
  - Authenticated APIs: `GET /api/v1/tools`, `GET/PUT /api/v1/agents/{agent_id}/tools`, plus extended execution responses containing recorded `tool_calls`.
  - Frontend **Authorized Tools** panel on `/agents/[id]`, Playground tool-call execution summary/cards, and expandable tool-call sequences in Execution History.

> **Note on local Ollama model compatibility:** Locally installed `phi3:mini` (`capabilities: completion`) and `moondream:latest` (`capabilities: completion, vision`) do **not** advertise native `tools` capability. Normal `phi3:mini` chat inference works live; live model-initiated tool calling requires pulling a tool-capable Ollama model such as `qwen2.5:3b` or `llama3.2`.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui, Lucide Icons, HttpOnly BFF route handlers |
| Backend | Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2.x Async, asyncpg, Alembic, httpx, PyJWT, argon2-cffi, Uvicorn |
| Local LLM | Ollama native HTTP API (`http://127.0.0.1:11434`) |
| Testing & QA | Pytest, pytest-asyncio, httpx2, aiosqlite (isolated fallback), Ruff, ESLint, TypeScript |
| Database | PostgreSQL (schema DDL verified offline; live PostgreSQL verification pending) |

## Quick Start

1. Copy `.env.example` to `.env`, configure `AGENTFLOW_DATABASE_URL`, generate a >= 32-char `AGENTFLOW_JWT_SECRET_KEY`, and verify `AGENTFLOW_OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`).
2. Start Ollama (models are never downloaded automatically).
3. Apply migrations in `backend/`: `alembic upgrade head`.
4. Start backend: `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
5. Start frontend: `cd frontend && npm install && npm run dev`.
6. Sign in at `http://localhost:3000/login`, configure agents and enable tools at `/agents/[id]`, and run them in `/agents/[id]/playground`.

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full details.
