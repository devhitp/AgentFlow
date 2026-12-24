# AgentFlow

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform for creating, configuring, executing, monitoring, and evaluating intelligent AI agents and multi-agent workflows — powered locally by Ollama and LangGraph.

## Current Development Status

**Sprint 6 — RAG & Persistent Agent Memory (Implemented)**

- **Sprint 0:** Monorepo (`frontend/`, `backend/`, `docs/`), FastAPI factory, `GET /health`, Next.js App Router + Tailwind + shadcn/ui shell.
- **Sprint 1:** SQLAlchemy 2.x async (`asyncpg`), Alembic (`0001_create_users_table`), `User` model, Argon2id hashing, PyJWT access tokens, `/api/v1/auth/*`.
- **Sprint 2:** `Agent` model (`0002_create_agents_table`), owner-scoped CRUD APIs under `/api/v1/agents`, HttpOnly cookie BFF bridge, `/login` & `/agents` UI.
- **Sprint 3:** Provider abstraction (`backend/app/providers/`), native Ollama client, `agent_executions` (`0003`), Playground & execution history.
- **Sprint 4:** Explicit tool registry (`calculator`, `current_datetime`), `agent_tool_bindings` & `agent_execution_tool_calls` (`0004`), bounded multi-round tool orchestration, Authorized Tools UI.
- **Sprint 5:** Real `LangGraph` `StateGraph` orchestration engine (`backend/app/workflows/`), safe DAG validation, conditional routing DSL, prompt templates, step-by-step persistence (`0005`), `/workflows` UI.
- **Sprint 6:**
  - Embedding provider abstraction (`backend/app/embeddings/`) backed by Ollama native `POST /api/embed` with strict dimension and finiteness validation.
  - PostgreSQL + `pgvector` schema and Alembic migration `0006_add_rag_and_memory` (`CREATE EXTENSION IF NOT EXISTS vector`, `vector(768)`, HNSW cosine index, `knowledge_bases`, `knowledge_documents`, `document_chunks`, `agent_knowledge_bindings`, `agent_memories`, `agent_executions.retrieval_metadata_json`).
  - Safe PDF/TXT/Markdown extraction (no OCR, no disk writes, path traversal sanitization, SHA-256 deduplication) and deterministic overlapping chunker (`~800` tokens / `3200` chars, `~120` tokens / `480` chars overlap).
  - Real `PgVectorRetrievalRepository` using cosine similarity on PostgreSQL; explicitly returns `501 vector_search_requires_postgresql` on SQLite (never fakes vector search).
  - Explicit persistent agent memory CRUD (`/api/v1/agents/{agent_id}/memories`); conversations are **never** saved automatically.
  - `AgentExecutionService` & LangGraph workflow integration injecting memory and delimited untrusted knowledge reference blocks with persisted source citations.
  - Frontend UI: `/knowledge`, `/knowledge/[id]`, Agent detail Knowledge & Memory panels, Playground & Execution History citations, and Workflow step source inspection.

> **Checkpointing & Ingestion note:** Sprint 5–6 persist workflow steps and document ingestion states immediately via SQLAlchemy. Durable process-crash resume (PostgreSQL LangGraph checkpointer) and distributed job queues (Redis/Celery) are reserved for later sprints.

> **PostgreSQL & Ollama notes:** Offline PostgreSQL DDL is verified for `0001`–`0006` (including `CREATE EXTENSION IF NOT EXISTS vector` and HNSW index); live PostgreSQL + `pgvector` verification remains pending. Locally installed Ollama (`0.40.25`) supports `phi3:mini` for chat inference, but no embedding model (e.g. `nomic-embed-text`) is currently installed—models are never pulled automatically. Live tool calling likewise requires a tool-capable model such as `qwen2.5:3b` or `llama3.2`.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui, Lucide Icons, HttpOnly BFF route handlers |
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
