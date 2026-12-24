# AgentFlow — Development Roadmap (Sprint 0–11)

This roadmap organizes AgentFlow into incremental, verifiable sprints. Each sprint delivers working software, documentation updates, and automated checks.

| Sprint | Focus | Key Objectives & Expected Deliverables |
| --- | --- | --- |
| **Sprint 0** *(Current)* | Project Foundation | Monorepo structure, FastAPI foundation (`GET /health`, Pydantic config, error handlers, Pytest, Ruff), Next.js App Router + Tailwind + shadcn/ui shell, dashboard placeholders, core docs, initial Git commit. |
| **Sprint 1** | Core Persistence & Migrations | PostgreSQL integration (SQLAlchemy async + Alembic), Docker Compose dev stack for DB, base entity conventions, `/api/v1` router prefix, frontend-to-backend health status integration. |
| **Sprint 2** | Agent Registry (CRUD) | Agent data model and versioning, Pydantic schemas, CRUD REST endpoints, validation rules, frontend Agents list/detail/create views backed by live API data. |
| **Sprint 3** | Local LLM Inference (Ollama) | Provider abstraction layer, Ollama client adapter, model discovery endpoint, health readiness checks for LLM runtime, configurable temperature/system prompt/context parameters. |
| **Sprint 4** | Tool Registry & Sandboxed Execution | Typed tool definitions, built-in safe utility tools (e.g., calculator, structured HTTP/fetch stub with policy controls), JSON schema validation, tool execution audit records. |
| **Sprint 5** | Workflow Specs & Graph Engine (LangGraph) | Declarative workflow graph schema (nodes, edges, conditional routing), LangGraph compiler/runner for single- and multi-agent flows, synchronous dry-run validation. |
| **Sprint 6** | Async Execution (Redis & Celery) | Redis broker and result backend, Celery worker service, asynchronous run submission, retries/timeouts/cancellation, run lifecycle state machine (`queued`, `running`, `completed`, `failed`, `cancelled`). |
| **Sprint 7** | Real-Time Observability & Traces | Step-level trace capture (inputs, outputs, latency, errors, token counts), Redis Pub/Sub + SSE streaming endpoint, live execution timeline UI in Next.js. |
| **Sprint 8** | Knowledge Base & Memory (`pgvector`) | Document ingestion pipeline, chunking and embedding adapter (local embedding model), `pgvector` similarity search service, agent memory retrieval attached to workflow nodes. |
| **Sprint 9** | Evaluation & Regression Suite | Evaluation datasets, repeatable benchmark runners across agent/prompt/model revisions, scoring evaluators, side-by-side comparison UI and historical trend views. |
| **Sprint 10** | Auth, Workspaces & Security Hardening | User authentication and API keys, workspace scoping, encrypted provider secret storage, rate limiting, security audit, and stricter production CORS/CSP defaults. |
| **Sprint 11** | Production Packaging & Release | Full Docker Compose / container hardening, CI pipeline (lint, typecheck, test, build), backup/migration runbook, performance profiling, v1.0 release documentation. |

## Guiding Delivery Rules

- Every sprint keeps the repository runnable and verified before moving forward.
- Future infrastructure (LangGraph, Ollama, PostgreSQL/pgvector, Redis/Celery, Docker) is introduced only in the sprint that actively uses it.
- Placeholder UI elements must remain honest about what is and is not yet implemented.
