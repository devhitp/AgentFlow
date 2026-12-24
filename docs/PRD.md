# AgentFlow — Product Requirements Document (PRD)

## 1. Product Vision

AgentFlow is an AI Agent Management and Orchestration Platform built for developers and AI engineers who need a structured, transparent, and maintainable way to design, run, observe, and evaluate intelligent agents and multi-agent workflows.

## 2. Target Users

- **AI / ML Engineers** building multi-step agentic pipelines who need inspection, debugging, and regression testing.
- **Full-Stack Developers** integrating tool-calling agents and workflows into products without brittle glue code.
- **Platform & Engineering Leads** tracking workflow reliability, latency, failure modes, and model behavior across environments.
- **Technical Evaluators & Learners** exploring production-minded local-first AI architecture powered by open models.

## 3. Core Problems Solved

1. **Fragmented Agent Prototyping:** Agent definitions, prompts, model settings, and tool wiring are often scattered across ad-hoc scripts.
2. **Opaque Execution:** Multi-agent runs fail silently when developers cannot inspect intermediate states, tool calls, or branching decisions.
3. **Lack of Repeatable Evaluation:** Prompt/model changes ship without structured benchmarks or regression history.
4. **Heavy Vendor Lock-In:** Development workflows should support local inference (Ollama) alongside pluggable providers.
5. **Unreliable Long-Running Workflows:** Complex agent graphs require async orchestration, retries, timeouts, and cancellation.

## 4. Functional Requirements

### Sprint 0 — Foundation (Complete)
- **FR-0.1:** Clean monorepo separating `frontend/` and `backend/`.
- **FR-0.2:** FastAPI backend exposing `GET /health` with structured service metadata.
- **FR-0.3:** Typed Pydantic environment configuration and consistent JSON error envelopes.
- **FR-0.4:** Next.js App Router dashboard shell and overview placeholders.

### Sprint 1 — Database & Authentication (Complete)
- **FR-1.1:** Async SQLAlchemy 2.x + `asyncpg` PostgreSQL layer with Alembic migrations.
- **FR-1.2:** `User` account model with Argon2id hashing and UUID PKs.
- **FR-1.3:** Registration, login (JWT access tokens), and protected `GET /api/v1/auth/me`.

### Sprint 2 — Agent Creation & Configuration (Complete)
- **FR-2.1:** Create, list (paginated), retrieve, partially update, and delete user-owned agent configurations.
- **FR-2.2:** Strict per-user ownership enforcement across all agent endpoints (cross-user access returns `404`).
- **FR-2.3:** Validate agent name, system prompt, model identifier, provider (`ollama`), temperature (`0–2`), and `max_tokens` (`1–32768`); reject unknown fields (including API keys).
- **FR-2.4:** Frontend `/login` and `/agents` management pages connected through a secure `HttpOnly` cookie BFF session bridge.

### Planned Capabilities (Sprint 3–11)
- **FR-3:** Local LLM inference via Ollama adapter.
- **FR-4:** Typed tool registry and sandboxed execution.
- **FR-5:** Multi-agent workflow graph builder and LangGraph engine.
- **FR-6:** Async execution via Redis/Celery with streaming step traces.
- **FR-7:** Document ingestion & `pgvector` knowledge base memory.
- **FR-8:** Evaluation datasets and regression comparisons.

## 5. Non-Functional Requirements

- **Security:** Argon2id hashing, strict JWT validation, `HttpOnly` cookie storage in browser (never `localStorage`), owner-scoped DB queries, no API keys stored in agent records, sanitized error responses.
- **Maintainability:** Clear separation of routes, dependencies, services, schemas, models, and provider registry.
- **Portability:** SQLAlchemy 2.x `Uuid` and `DateTime(timezone=True)` types for native PostgreSQL DDL.
- **Usability:** Minimal, responsive developer-tool aesthetic with clear loading, empty, validation, and error states.
