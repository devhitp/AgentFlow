# AgentFlow — Product Requirements Document (PRD)

## 1. Product Vision

AgentFlow is an AI Agent Management and Orchestration Platform for developers and AI engineers to design, execute, observe, and evaluate intelligent agents and multi-agent workflows with a local-first architecture.

## 2. Implemented Capabilities

### Sprint 0 — Foundation
- Clean monorepo separating `frontend/` and `backend/`, FastAPI `GET /health`, Next.js App Router dashboard shell.

### Sprint 1 — Database & Authentication
- Async SQLAlchemy 2.x + `asyncpg` + Alembic migrations, `User` model, Argon2id hashing, JWT auth under `/api/v1/auth/*`.

### Sprint 2 — Agent Registry
- `Agent` model (`0002_create_agents_table`), owner-scoped CRUD under `/api/v1/agents`, HttpOnly cookie BFF session bridge, `/login` and `/agents` pages.

### Sprint 3 — Local LLM Integration & Agent Execution
- **FR-3.1:** Provider abstraction (`ModelProvider`) with Ollama native HTTP API implementation (`GET /api/version`, `GET /api/tags`, `POST /api/chat`).
- **FR-3.2:** Dynamic connectivity status and installed-model discovery (no hardcoded model lists, no automatic downloads).
- **FR-3.3:** Pre-flight verification (ownership, active status, supported provider, installed model availability).
- **FR-3.4:** Single-turn non-streaming agent execution passing system prompt, user message, `temperature`, and `max_tokens` (`num_predict`).
- **FR-3.5:** Persistent execution history (`agent_executions`) with status lifecycle (`pending` → `running` → `succeeded`/`failed`), token counts, and duration metrics.
- **FR-3.6:** Authenticated Agent Playground (`/agents/[id]/playground`) displaying only real backend responses and paginated execution history.

## 3. Planned Capabilities (Sprint 4–11)
- Tool registry and sandboxed execution, LangGraph multi-agent orchestration, Redis/Celery async workers, streaming traces, `pgvector` RAG memory, evaluations, auth hardening, and Docker packaging.

## 4. Non-Functional Requirements
- Strict ownership enforcement on agents and executions (uniform `404` on missing/cross-user IDs).
- SSRF hardening: provider base URL configured exclusively via validated environment variables, `follow_redirects=False`, no user-supplied URLs.
- Zero logging of prompts, model outputs, credentials, tokens, or internal provider URLs.
- Bounded connection and read timeouts; clean shutdown disposal of shared HTTP clients.
