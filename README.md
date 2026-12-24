# AgentFlow

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform for creating, configuring, executing, monitoring, and evaluating intelligent AI agents and multi-agent workflows — powered locally by Ollama and LangGraph.

## Current Development Status

**Sprint 7 — Visual Workflow Builder & Execution Visualization (Implemented)**

- **Sprint 0:** Monorepo (`frontend/`, `backend/`, `docs/`), FastAPI factory, `GET /health`, Next.js App Router + Tailwind + shadcn/ui shell.
- **Sprint 1:** SQLAlchemy 2.x async (`asyncpg`), Alembic (`0001_create_users_table`), `User` model, Argon2id hashing, PyJWT access tokens, `/api/v1/auth/*`.
- **Sprint 2:** `Agent` model (`0002_create_agents_table`), owner-scoped CRUD APIs under `/api/v1/agents`, HttpOnly cookie BFF bridge, `/login` & `/agents` UI.
- **Sprint 3:** Provider abstraction (`backend/app/providers/`), native Ollama client, `agent_executions` (`0003`), Playground & execution history.
- **Sprint 4:** Explicit tool registry (`calculator`, `current_datetime`), `agent_tool_bindings` & `agent_execution_tool_calls` (`0004`), bounded multi-round tool orchestration, Authorized Tools UI.
- **Sprint 5:** Real `LangGraph` `StateGraph` orchestration engine (`backend/app/workflows/`), safe DAG validation, conditional routing DSL, prompt templates, step-by-step persistence (`0005`), `/workflows` UI.
- **Sprint 6:** Embedding provider abstraction (`POST /api/embed`), PostgreSQL + `pgvector` schema & HNSW index (`0006`), safe PDF/TXT/Markdown extraction & chunking, explicit persistent agent memory, RAG source citations in Playground & workflow traces.
- **Sprint 7:**
  - Production visual workflow builder powered by `@xyflow/react` under `frontend/src/components/workflows/` with pure mapping/validation/history/polling helpers under `frontend/src/lib/workflows/`.
  - Custom `Start`, `Agent`, `Condition`, and `End` nodes, searchable drag-and-drop & click-to-add palette, edge routing inspector, minimap, zoom/pan controls, and self-loop prevention.
  - Lossless bidirectional synchronization between React Flow graphs and the existing strict backend schema (visual `Condition` nodes compile cleanly into backend conditional `WorkflowEdge` rules; `start`/`end` UI labels stay editor-only).
  - Bounded undo/redo stack (50 snapshots, `Ctrl/Cmd+Z` and `Ctrl/Cmd+Shift+Z`), dirty-state & `beforeunload` warnings, and client-side pre-validation matching `WorkflowValidationService` with click-to-focus issues.
  - Real backend execution via LangGraph with visual node status overlays (`idle`, `running`, `succeeded`, `failed`), bounded exponential-backoff polling with `AbortController` cleanup, and clickable node execution details showing tool call summaries and Sprint 6 RAG retrieved knowledge sources.
  - Routes: `/workflows/new` (Visual Builder / Form toggle), `/workflows/[id]/edit`, and `/workflows/[id]/executions/[executionId]` (Visual Trace / Step List toggle).

> **Checkpointing & Ingestion note:** Sprint 5–6 persist workflow steps and document ingestion states immediately via SQLAlchemy. Durable process-crash resume (PostgreSQL LangGraph checkpointer) and distributed job queues (Redis/Celery) are reserved for later sprints.

> **PostgreSQL & Ollama notes:** Offline PostgreSQL DDL is verified for `0001`–`0006` (including `CREATE EXTENSION IF NOT EXISTS vector` and HNSW index); live PostgreSQL + `pgvector` verification remains pending. Locally installed Ollama (`0.40.25`) supports `phi3:mini` for chat inference, but no embedding model (e.g. `nomic-embed-text`) is currently installed—models are never pulled automatically. Live tool calling likewise requires a tool-capable model such as `qwen2.5:3b` or `llama3.2`.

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
5. Start frontend: `cd frontend && npm install && npm run dev`.
6. Sign in at `http://localhost:3000/login`, create agents at `/agents`, manage documents at `/knowledge`, and run workflows at `/workflows`.

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full documentation.
