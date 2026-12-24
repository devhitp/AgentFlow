# AgentFlow — Development Roadmap (Sprint 0–11)

| Sprint | Focus | Status | Key Objectives & Deliverables |
| --- | --- | --- | --- |
| **Sprint 0** | Project Foundation | Complete | Monorepo, FastAPI (`GET /health`), Next.js App Router + Tailwind + shadcn/ui shell (`c5d90d9`). |
| **Sprint 1** | Database & Auth Foundation | Complete | Async SQLAlchemy 2.x (`asyncpg`), Alembic (`0001_create_users_table`), Argon2id, PyJWT, `/api/v1/auth/*` (`d51ffc2`). |
| **Sprint 2** | Agent Creation & Configuration | Complete | `Agent` model (`0002_create_agents_table`), owner-scoped CRUD APIs, HttpOnly BFF bridge, `/login` & `/agents` UI (`21864a9`). |
| **Sprint 3** | Local LLM Integration & Execution | Complete | Provider abstraction, Ollama native client, `agent_executions` (`0003`), execution service & APIs, Playground & history UI (`719b5ad`). |
| **Sprint 4** | Tool Calling & Execution Engine | Complete | Tool protocol/registry/executor, safe `calculator` & `current_datetime`, `agent_tool_bindings` & `agent_execution_tool_calls` (`0004`), bounded orchestration (`c35cf1d`). |
| **Sprint 5** | Multi-Agent Orchestration (LangGraph) | Complete | `LangGraph` `StateGraph` compiler, DAG validator, safe conditional routing & templates, `0005_create_workflows_tables`, `/workflows` management & trace UI. |
| **Sprint 6** | Async Execution (Redis & Celery) | Planned | Job broker, background workers, retries/timeouts/cancellation, run state machine. |
| **Sprint 7** | Visual Workflow Editor & Streaming | Planned | React Flow visual editor, real-time SSE trace streaming. |
| **Sprint 8** | Knowledge Base & Memory (`pgvector`) | Planned | Document ingestion, chunking, local embeddings, `pgvector` similarity retrieval. |
| **Sprint 9** | Evaluation & Regression Suite | Planned | Evaluation datasets, automated scoring across agent/model revisions, comparison UI. |
| **Sprint 10** | Auth Hardening & Durable Checkpoints | Planned | Refresh-token rotation, PostgreSQL LangGraph checkpointer, workspaces, RBAC. |
| **Sprint 11** | Production Packaging & Release | Planned | Docker Compose hardening, CI pipeline, backup/migration runbooks, v1.0 release. |
