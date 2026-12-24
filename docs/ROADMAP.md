# AgentFlow — Development Roadmap (Sprint 0–11)

| Sprint | Focus | Status | Key Objectives & Deliverables |
| --- | --- | --- | --- |
| **Sprint 0** | Project Foundation | Complete | Monorepo, FastAPI (`GET /health`), Next.js App Router + Tailwind + shadcn/ui shell (`c5d90d9`). |
| **Sprint 1** | Database & Auth Foundation | Complete | Async SQLAlchemy 2.x (`asyncpg`), Alembic (`0001_create_users_table`), Argon2id, PyJWT, `/api/v1/auth/*` (`d51ffc2`). |
| **Sprint 2** | Agent Creation & Configuration | Complete | `Agent` model (`0002_create_agents_table`), owner-scoped CRUD APIs, HttpOnly BFF bridge, `/login` & `/agents` UI (`21864a9`). |
| **Sprint 3** | Local LLM Integration & Execution | Complete | Provider abstraction, Ollama native client, `agent_executions` (`0003`), execution service & APIs, Playground & history UI (`719b5ad`). |
| **Sprint 4** | Tool Calling & Execution Engine | Complete | Tool protocol/registry/executor, safe `calculator` & `current_datetime`, `agent_tool_bindings` & `agent_execution_tool_calls` (`0004`), bounded orchestration (`c35cf1d`). |
| **Sprint 5** | Multi-Agent Orchestration (LangGraph) | Complete | `LangGraph` `StateGraph` compiler, DAG validator, safe conditional routing & templates, `0005_create_workflows_tables`, `/workflows` management & trace UI (`67e89fb`). |
| **Sprint 6** | RAG & Persistent Agent Memory (`pgvector`) | Complete | Ollama `/api/embed` provider, `0006_add_rag_and_memory` (`pgvector` HNSW), PDF/TXT/MD extraction & chunking, owner-scoped KBs, explicit agent memories, RAG execution citations & UI (`ff79cb6`). |
| **Sprint 7** | Visual Workflow Builder & Execution Trace | Complete | React Flow (`@xyflow/react`) editor, `Start`/`Agent`/`Condition`/`End` nodes, lossless backend mapping, pre-validation, undo/redo, visual execution trace & source inspection (`0e57358`). |
| **Sprint 8** | Durable Execution & Human-in-the-Loop | Complete | Async `202` enqueue, DB-backed durable queue (`workflow_execution_jobs`, `FOR UPDATE SKIP LOCKED`), independent worker (`python -m app.worker`), `AsyncSQLAlchemyCheckpointSaver`, `approval` interrupt/resume, cooperative cancel, `/approvals` inbox (`0007`). |
| **Sprint 9** | Evaluation & Regression Suite | Planned | Evaluation datasets, automated scoring across agent/model revisions, comparison UI. |
| **Sprint 10** | Auth Hardening & Durable Checkpoints | Planned | Refresh-token rotation, PostgreSQL LangGraph checkpointer, workspaces, RBAC. |
| **Sprint 11** | Production Packaging & Release | Planned | Docker Compose hardening, CI pipeline, backup/migration runbooks, v1.0 release. |
