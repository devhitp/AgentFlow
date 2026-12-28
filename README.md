# AgentFlow (v1.0.0)

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform for creating, configuring, executing, monitoring, governing, and evaluating intelligent AI agents and multi-agent workflows — powered locally by Ollama, LangGraph, and PostgreSQL + pgvector.

## Status: V1.0.0 Release

All roadmap sprints are complete and committed on `master`. See [docs/RELEASE_NOTES_v1.0.0.md](docs/RELEASE_NOTES_v1.0.0.md) for full details.

## Key Capabilities

- **Authentication & Security:** Argon2id password hashing, PyJWT access tokens, HttpOnly cookie BFF proxy, fail-closed production config validation.
- **Agent Registry & Execution:** Owner-scoped agents, native Ollama provider integration, bounded tool calling (`calculator`, `current_datetime`), per-node `allowed_tools` narrowing, persistent execution & tool-call history.
- **Multi-Agent Orchestration (LangGraph):** Visual React Flow builder (`@xyflow/react`), sequential DAGs, conditional routing DSL, human-in-the-loop approvals, parallel fan-out/fan-in with safe state reducers, supervisor-worker delegation (`auto` JSON & `round_robin`), bounded retries & timeouts.
- **Durable Execution & Workers:** Async `202` enqueue with `Idempotency-Key`, DB-backed queues with `FOR UPDATE SKIP LOCKED` lease recovery, `AsyncSQLAlchemyCheckpointSaver`, independent worker (`python -m app.worker`), cooperative cancellation.
- **Advanced RAG & Memory:** Safe PDF, TXT, Markdown, CSV, JSON, and HTML ingestion, `pgvector` semantic search, dialect-safe lexical keyword search, RRF hybrid retrieval, optional local reranking, deterministic RAG evaluation (`P@K`, `R@K`, `MRR`, lexical grounding), and explicit persistent agent memory.
- **Evaluation & Benchmarking:** Immutable snapshots, 12 deterministic evaluators + optional Ollama LLM judge, isolated `run_agent_isolated()` execution, durable evaluation queue, regression comparisons, and `/evaluations` UI.
- **Enterprise Governance:** Organizations, RBAC (`owner`, `admin`, `developer`, `viewer`), uniform `404` tenant isolation, last-owner protection, usage/quota tracking, append-only sanitized audit logs, and `/governance` UI.
- **Observability & Operations:** Structured JSON/console logs with `X-Request-ID`, `/health`, `/ready`, `/api/v1/operations/metrics`, Prometheus metrics (`agentflow_provider_latency_ms_avg`), GitHub Actions CI, Dockerfiles, and `docker-compose.yml`.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui, React Flow (`@xyflow/react`), Lucide Icons |
| Backend | Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2.x Async, asyncpg, pgvector, pypdf, Alembic, LangGraph 1.3, httpx, PyJWT, argon2-cffi, Uvicorn |
| Local LLM | Ollama native HTTP API (`http://127.0.0.1:11434`) |
| Database | PostgreSQL 17 (Docker, `pgvector/pgvector:pg17`) (migrations `0001`–`0013`) |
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

## Architecture

AgentFlow uses a BFF pattern: the Next.js App Router frontend proxies API calls to the FastAPI backend via HttpOnly session cookies. The backend runs LangGraph state machines for workflow execution with persistent checkpoints stored in PostgreSQL.

```mermaid
flowchart LR
    subgraph Browser [Browser]
        UI[Next.js App Router UI]
    end
    subgraph BFF [Next.js BFF Layer]
        API[/api/* route handlers]
    end
    subgraph Backend [FastAPI Backend]
        APP[app.main:app]
        LG[LangGraph StateGraph]
        DB[(PostgreSQL + pgvector)]
    end
    subgraph Ollama [Ollama Local LLM]
        OLL[phi3:mini / nomic-embed-text]
    end
    UI -->|same-origin JSON + HttpOnly cookie| BFF
    BFF -->|Bearer JWT| APP
    APP --> LG
    LG -->|asyncpg| DB
    APP -->|httpx| OLL
```

Detailed architecture diagrams are in [`docs/architecture/`](docs/architecture/):

- [System Architecture](docs/architecture/system-architecture.md) — Full system topology
- [Agent Execution Flow](docs/architecture/agent-execution-flow.md) — End-to-end agent execution sequence
- [RAG Pipeline](docs/architecture/rag-pipeline.md) — Document ingestion through response generation
- [Multi-Agent Workflow](docs/architecture/multi-agent-workflow.md) — DAG orchestration, fan-out/fan-in, supervisor delegation
- [Security Architecture](docs/architecture/security-architecture.md) — Auth, RBAC, tenant isolation, AI safety

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), and [docs/RELEASE_NOTES_v1.0.0.md](docs/RELEASE_NOTES_v1.0.0.md) for full documentation.

## Project Structure

```
AgentFlow/
├── backend/                 # FastAPI API + background worker
│   ├── app/                 # Application source
│   ├── alembic/             # Database migrations (0001–0013)
│   ├── pyproject.toml       # Backend dependencies & ruff config
│   └── Dockerfile
├── frontend/                # Next.js 16 App Router UI
│   ├── src/
│   │   ├── app/             # App Router pages
│   │   ├── components/      # shadcn/ui + feature components
│   │   ├── lib/             # api-client, config, workflows
│   │   └── middleware.ts    # CSRF + security headers
│   ├── package.json
│   └── tests/               # Frontend unit tests
├── docs/                    # Architecture, deployment, release notes
├── .github/                 # CI workflow + issue/PR templates
├── LICENSE                  # MIT License
├── README.md
├── docker-compose.yml       # Multi-service local stack
└── .env.example             # Safe placeholder environment variables
```

## Ollama Models (Required)

AgentFlow requires the following Ollama models (never auto-downloaded):

```powershell
ollama pull phi3:mini          # LLM for agent execution
ollama pull nomic-embed-text   # Embeddings for RAG/knowledge
```

Optional: `moondream:latest` for vision capabilities.

Install Ollama from https://ollama.com if not already present.

## Docker Compose

```powershell
# From repository root
docker compose up -d --build
```

Services: `postgres` (5432), `api` (8000), `worker`, `frontend` (3000). All secrets must be supplied via `.env` — never hardcoded.

## Environment Configuration

See `.env.example` for the complete list of variables with safe placeholder values. Required production variables:

- `AGENTFLOW_ENVIRONMENT=production`
- `AGENTFLOW_DEBUG=false`
- `AGENTFLOW_DATABASE_URL=postgresql+asyncpg://<user>:<pass>@<host>:5432/<db>`
- `AGENTFLOW_JWT_SECRET_KEY` (32+ random characters)
- `AGENTFLOW_CORS_ORIGINS` (no wildcard `*` in production)
- `AGENTFLOW_ALLOW_REGISTRATION=false` (in production)

Never commit `.env` or `.env.local` — they contain real secrets.

## Security Limitations (V1.0)

The following are accepted limitations for the single-instance local deployment model:

1. In-memory rate limiter — per-process only; Redis upgrade needed for multi-instance.
2. No progressive login lockout — fixed-window limiter provides basic protection.
3. No idle/sliding session timeout — JWT expiry provides bounded lifetime.
4. No PostgreSQL RLS — application-level owner scoping + composite FKs.
5. No refresh token rotation — short-lived access tokens only.
6. Worker healthcheck — Docker checks process liveness only, not DB connectivity.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup, testing requirements, and pull request expectations. All contributions must preserve the existing security guarantees (owner-scoped reads, RBAC, HttpOnly cookies, fail-closed config).

## License

This project is licensed under the [MIT License](LICENSE).

Copyright (c) 2026 Hitesh Pareek.
