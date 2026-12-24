# AgentFlow

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform for creating, configuring, executing, monitoring, and evaluating AI agents and multi-agent workflows — powered locally by Ollama.

## Current Development Status

**Sprint 3 — Local LLM Integration & Agent Execution (Implemented)**

- **Sprint 0:** Monorepo (`frontend/`, `backend/`, `docs/`), FastAPI factory, `GET /health`, Next.js App Router + Tailwind + shadcn/ui shell.
- **Sprint 1:** SQLAlchemy 2.x async (`asyncpg`), Alembic (`0001_create_users_table`), `User` model, Argon2id hashing, PyJWT access tokens, `/api/v1/auth/*`.
- **Sprint 2:** `Agent` model & migration (`0002_create_agents_table`), owner-scoped CRUD APIs under `/api/v1/agents`, HttpOnly cookie BFF bridge, `/login` & `/agents` UI.
- **Sprint 3:**
  - Modular provider abstraction (`backend/app/providers/`) with reusable async `httpx` client lifecycle management.
  - Native Ollama integration (`GET /api/version`, `GET /api/tags`, `POST /api/chat` with `stream=false`, `temperature`, `num_predict`).
  - `agent_executions` persistence model & migration (`0003_create_agent_executions_table`).
  - Authenticated endpoints for Ollama status, installed models, agent execution, and owner-scoped execution history.
  - Frontend **Agent Playground** (`/agents/[id]/playground`) with live connectivity & model availability indicators, real inference output, metadata, and paginated execution history.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui, Lucide Icons, HttpOnly BFF route handlers |
| Backend | Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2.x Async, asyncpg, Alembic, httpx, PyJWT, argon2-cffi, Uvicorn |
| Local LLM | Ollama native HTTP API (`http://127.0.0.1:11434`) |
| Testing & QA | Pytest, pytest-asyncio, httpx2, aiosqlite (isolated fallback), Ruff, ESLint, TypeScript |
| Database | PostgreSQL (schema verified offline; live PostgreSQL verification pending) |

## Quick Start

1. Copy `.env.example` to `.env`, configure `AGENTFLOW_DATABASE_URL`, generate a >= 32-char `AGENTFLOW_JWT_SECRET_KEY`, and verify `AGENTFLOW_OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`).
2. Start Ollama and pull a small local model (for example `ollama pull phi3:mini`).
3. Apply migrations in `backend/`: `alembic upgrade head`.
4. Start backend: `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
5. Start frontend: `cd frontend && npm install && npm run dev`.
6. Sign in at `http://localhost:3000/login`, create an agent at `/agents`, and click **Open Playground**.

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for Ollama setup, troubleshooting, PostgreSQL configuration, and testing instructions.
