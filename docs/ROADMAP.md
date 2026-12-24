# AgentFlow — Development Roadmap (Sprint 0–11)

| Sprint | Focus | Status | Key Objectives & Deliverables |
| --- | --- | --- | --- |
| **Sprint 0** | Project Foundation | Complete | Monorepo structure, FastAPI (`GET /health`), Next.js App Router + Tailwind + shadcn/ui shell, core docs, initial Git commit (`c5d90d9`). |
| **Sprint 1** | Database & Auth Foundation | Complete | Async SQLAlchemy 2.x (`asyncpg`), Alembic (`0001_create_users_table`), `User` model, Argon2id, PyJWT, `/api/v1/auth/{register,login,me}` (`d51ffc2`). |
| **Sprint 2** | Agent Creation & Configuration | Complete | `Agent` model & migration `0002_create_agents_table`, provider registry (`ollama`), owner-scoped `AgentService` & CRUD APIs, HttpOnly cookie BFF bridge, `/login` and `/agents` UI. |
| **Sprint 3** | Local LLM Inference (Ollama) | Planned | Ollama runtime adapter, model discovery, readiness checks, single-agent test run endpoint. |
| **Sprint 4** | Tool Registry & Sandboxed Execution | Planned | Typed tool schemas, safe built-in utilities, permission policies, tool audit logs. |
| **Sprint 5** | Workflow Specs & Graph Engine (LangGraph) | Planned | Declarative multi-agent graph schema, LangGraph compiler/runner, dry-run validation. |
| **Sprint 6** | Async Execution (Redis & Celery) | Planned | Job broker, background workers, retries/timeouts/cancellation, run state machine. |
| **Sprint 7** | Real-Time Observability & Traces | Planned | Step-level trace capture, Redis Pub/Sub + SSE streaming, live execution timeline UI. |
| **Sprint 8** | Knowledge Base & Memory (`pgvector`) | Planned | Document ingestion, chunking, local embeddings, `pgvector` similarity retrieval. |
| **Sprint 9** | Evaluation & Regression Suite | Planned | Evaluation datasets, automated scoring across agent/model revisions, comparison UI. |
| **Sprint 10** | Auth Hardening & Workspaces | Planned | Refresh-token rotation, workspaces, RBAC, encrypted secret vaulting, rate limiting. |
| **Sprint 11** | Production Packaging & Release | Planned | Docker Compose hardening, CI pipeline, backup/migration runbooks, v1.0 release. |
