# AgentFlow (v1.0.0)

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform for creating, configuring, executing, monitoring, governing, and evaluating intelligent AI agents and multi-agent workflows — powered locally by Ollama, LangGraph, and PostgreSQL + pgvector.

## Status: V1.0.0 Release

All roadmap sprints (`Sprint 0`–`Sprint 16`) are complete and committed locally on `master`. See [docs/RELEASE_NOTES_V1.0.md](docs/RELEASE_NOTES_V1.0.md) and [docs/ROADMAP.md](docs/ROADMAP.md) for full details.

## Key Capabilities

- **Authentication & Security:** Argon2id password hashing, PyJWT access tokens, HttpOnly cookie BFF proxy, fail-closed production config validation.
- **Agent Registry & Execution:** Owner-scoped agents, native Ollama provider integration, bounded tool calling (`calculator`, `current_datetime`), per-node `allowed_tools` narrowing, persistent execution & tool-call history.
- **Multi-Agent Orchestration (LangGraph):** Visual React Flow builder (`@xyflow/react`), sequential DAGs, conditional routing DSL, human-in-the-loop approvals, **parallel fan-out / fan-in** with safe state reducers, **supervisor-worker delegation** (`auto` JSON & `round_robin`, allowlist enforcement, loop detection, child step lineage), bounded retries & timeouts.
- **Durable Execution & Workers:** Async `202` enqueue with `Idempotency-Key`, DB-backed queues with `FOR UPDATE SKIP LOCKED` lease recovery, `AsyncSQLAlchemyCheckpointSaver`, independent worker (`python -m app.worker`), cooperative cancellation.
- **Advanced RAG & Memory:** Safe PDF, TXT, Markdown, CSV, JSON, and HTML ingestion, `pgvector` semantic search, dialect-safe lexical keyword search, **RRF hybrid retrieval**, optional local reranking, deterministic RAG evaluation (`P@K`, `R@K`, `MRR`, lexical grounding), and explicit persistent agent memory.
- **Evaluation & Benchmarking:** Immutable snapshots, 12 deterministic evaluators + optional Ollama LLM judge, isolated `run_agent_isolated()` execution, durable evaluation queue, regression comparisons, and `/evaluations` UI.
- **Enterprise Governance:** Organizations, RBAC (`owner`, `admin`, `developer`, `viewer`), uniform `404` tenant isolation, last-owner protection, usage/quota tracking, append-only sanitized audit logs, and `/governance` UI.
- **Observability & Operations:** Structured JSON/console logs with `X-Request-ID`, `/health`, `/ready`, `/api/v1/operations/metrics` (`metrics_scope: "process_local"` + live DB-backed `evaluation_db` counters), Prometheus metrics (`agentflow_provider_latency_ms_avg`), GitHub Actions CI, Dockerfiles, and `docker-compose.yml`.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui, React Flow (`@xyflow/react`), Lucide Icons |
| Backend | Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2.x Async, asyncpg, pgvector, pypdf, Alembic, LangGraph 1.3, httpx, PyJWT, argon2-cffi, Uvicorn |
| Local LLM | Ollama native HTTP API (`http://127.0.0.1:11434`) |
| Database | PostgreSQL 17 (Docker, pgvector/pgvector:pg17) (migrations `0001`–`0012`) |
| Testing & CI | Pytest, pytest-asyncio, Ruff, ESLint, TypeScript, Node test runner, GitHub Actions |

## Quick Start (Local)

1. Copy `.env.example` to `.env` and configure `AGENTFLOW_DATABASE_URL`, a 32+ char `AGENTFLOW_JWT_SECRET_KEY`, and `AGENTFLOW_OLLAMA_BASE_URL`.
2. Start Ollama (models are never downloaded automatically).
3. Apply migrations: `cd backend && .\.venv\Scripts\alembic.exe upgrade head`.
4. Start API: `cd backend && .\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000`.
5. Start worker (separate terminal): `cd backend && .\.venv\Scripts\python.exe -m app.worker`.
6. Start frontend: `cd frontend && npm install && npm run dev`.
7. Open `http://localhost:3000/login` — navigate `/agents`, `/workflows`, `/approvals`, `/knowledge`, `/evaluations`, `/governance`, and `/operations`.

## Testing

```powershell
# Backend
Set-Location backend
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\python.exe -m pytest -v
# Live PostgreSQL + pgvector tests (requires AGENTFLOW_TEST_DATABASE_URL -> agentflow_test)
.\.venv\Scripts\python.exe -m pytest -v -m postgres

# Frontend
Set-Location frontend
npm run lint
npm run typecheck
npm test
npm run build
```

## Architecture Diagrams

Detailed architecture diagrams are in [`docs/architecture/`](docs/architecture/):

- [System Architecture](docs/architecture/system-architecture.md) � Full system topology with Mermaid diagrams
- [Agent Execution Flow](docs/architecture/agent-execution-flow.md) � End-to-end agent execution sequence
- [RAG Pipeline](docs/architecture/rag-pipeline.md) � Document ingestion through response generation
- [Multi-Agent Workflow](docs/architecture/multi-agent-workflow.md) � DAG orchestration, fan-out/fan-in, supervisor delegation
- [Security Architecture](docs/architecture/security-architecture.md) � Auth, RBAC, tenant isolation, AI safety

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), and [docs/RELEASE_NOTES_V1.0.md](docs/RELEASE_NOTES_V1.0.md) for full documentation.

## Ollama Models (Required)

AgentFlow requires the following Ollama models (never auto-downloaded):

```powershell
ollama pull phi3:mini          # LLM for agent execution
ollama pull nomic-embed-text   # Embeddings for RAG/knowledge
```

Optional: `moondream:latest` for vision capabilities.

## Security Limitations (V1.0)

The following are accepted limitations for the single-instance local deployment model:

1. **In-memory rate limiter** — per-process only; Redis upgrade needed for multi-instance.
2. **No progressive login lockout** — fixed-window limiter provides basic protection.
3. **No idle/sliding session timeout** — JWT expiry provides bounded lifetime.
4. **No PostgreSQL RLS** — application-level owner scoping + composite FKs.
5. **No refresh token rotation** — short-lived access tokens only.
6. **JWT revocation sentinel concurrency** — fail-closed on same-second edge case.
7. **Worker healthcheck** — Docker checks process liveness only, not DB connectivity.

## PostgreSQL Identity

AgentFlow uses **PostgreSQL 17** (Docker image `pgvector/pgvector:pg17`) as its application database. A native Windows PostgreSQL 19 installation may coexist on the development machine but is **not** an application dependency and is not used by the Docker Compose stack.

## PostgreSQL Integration Tests

```powershell
# Requires a disposable test database (never use production 'agentflow')
$env:AGENTFLOW_TEST_DATABASE_URL="postgresql+asyncpg://agentflow_user:PASS@127.0.0.1:5432/agentflow_test"
.\.venv\Scripts\python.exe -m pytest -v -m postgres
```

Tests must target `agentflow_test` only. The test suite enforces this via a safety check.
