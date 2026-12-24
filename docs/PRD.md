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
- Provider abstraction (`ModelProvider`) with Ollama native HTTP API (`GET /api/version`, `GET /api/tags`, `POST /api/chat`).
- Persistent execution history (`agent_executions`) and authenticated Agent Playground (`/agents/[id]/playground`).

### Sprint 4 — Tool Calling & Agent Execution Engine
- **FR-4.1:** Explicit tool registry (`ToolRegistry`) with normalized `Tool` protocol and zero dynamic module imports.
- **FR-4.2:** Safe read-only built-in tools: `calculator` (AST arithmetic without `eval`/`exec`) and `current_datetime` (UTC ISO-8601).
- **FR-4.3:** Persistent per-agent tool permission bindings (`agent_tool_bindings`) with strict ownership checks; disabled tools are never sent to the model or executed.
- **FR-4.4:** Ollama provider extension supporting `tools` definitions, strict `tool_calls` parsing, and `role="tool"` result messages.
- **FR-4.5:** Bounded orchestration loop enforcing server-side round, call-count, timeout, argument-size, output-size, and context-size limits.
- **FR-4.6:** Persistent tool-call audit records (`agent_execution_tool_calls`) linked to executions with round/sequence order, validated arguments, status, sanitized output/error, and duration.
- **FR-4.7:** Frontend tool permission panel on `/agents/[id]`, distinct tool-call/result cards and execution summary in Playground, and expandable tool-call sequences in Execution History.

## 3. Planned Capabilities (Sprint 5–11)
- Multi-agent LangGraph orchestration, Redis/Celery async workers, streaming traces, `pgvector` RAG memory, evaluations, auth hardening, and Docker packaging.

## 4. Non-Functional & Security Requirements
- Treat all model-generated tool names and arguments as untrusted input.
- No shell execution, arbitrary Python execution, unrestricted filesystem access, or unrestricted HTTP tools.
- Never silently fabricate tool-call results or execute malformed/unauthorized calls.
- Never log raw prompts, model outputs, credentials, tokens, or sensitive tool payloads.
- All browser sessions use `HttpOnly` cookies (never `localStorage`/`sessionStorage`).
