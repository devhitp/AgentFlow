# AgentFlow

**AI Agent Management and Orchestration Platform**

Official repository: https://github.com/devhitp/AgentFlow.git

AgentFlow is an AI engineering platform designed to help developers and teams create, configure, execute, monitor, and evaluate intelligent AI agents and multi-agent workflows.

## Current Development Status

**Sprint 2 — Agent Creation & Configuration (Implemented)**

Implemented across Sprint 0–2:
- **Sprint 0:** Monorepo structure (`frontend/`, `backend/`, `docs/`), FastAPI app factory, `GET /health`, Next.js App Router + Tailwind + shadcn/ui shell.
- **Sprint 1:** SQLAlchemy 2.x async (`asyncpg`), Alembic migrations (`0001_create_users_table`), `User` model, Argon2id password hashing, PyJWT access tokens, `/api/v1/auth/{register,login,me}`.
- **Sprint 2:**
  - `Agent` ORM model (`agents` table with FK to `users.id`, indexed `owner_id`, explicit DB `CheckConstraint`s, timezone-aware timestamps) and Alembic migration `0002_create_agents_table`.
  - Modular model provider registry (`app/core/providers.py`) supporting `ollama` initially (no LLM calls or API keys stored).
  - Strictly owner-scoped `AgentService` returning uniform `404` responses when an agent does not exist or belongs to another user.
  - Authenticated CRUD API under `/api/v1/agents` with bounded pagination (`limit`/`offset`) and strict Pydantic validation (`extra="forbid"`).
  - Frontend HttpOnly cookie BFF session bridge (`/api/auth/*`, `/api/agents/*`) — JWTs are never stored in `localStorage`.
  - Frontend Account (`/login`) and Agents management UI (`/agents`, `/agents/new`, `/agents/[id]`) with validation, loading, empty, error states, editing, and delete confirmation.

Deferred to later sprints:
- Actual LLM inference and Ollama runtime calls (Sprint 3)
- Tool registry and execution (Sprint 4)
- Multi-agent LangGraph orchestration (Sprint 5)
- Async Redis/Celery workers & run traces (Sprint 6–7)
- `pgvector` knowledge base & evaluations (Sprint 8–9)
- Refresh-token rotation & Docker packaging

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui, Lucide Icons, HttpOnly BFF route handlers |
| Backend | Python 3.11+, FastAPI, Pydantic / pydantic-settings, SQLAlchemy 2.x Async, asyncpg, Alembic, PyJWT, argon2-cffi, Uvicorn |
| Testing & QA | Pytest, pytest-asyncio, httpx2, aiosqlite (isolated fallback), Ruff, ESLint, TypeScript (`tsc --noEmit`) |
| Database | PostgreSQL (schema verified offline; live local PostgreSQL verification pending) |

## Repository Structure

```text
AgentFlow/
├── backend/
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/
│   │       ├── 0001_create_users_table.py
│   │       └── 0002_create_agents_table.py
│   ├── alembic.ini
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py                # DbSession, AuthService, AgentService, CurrentUser
│   │   │   ├── router.py              # /health and /api/v1/{auth,agents}
│   │   │   └── routes/ (health.py, auth.py, agents.py)
│   │   ├── core/ (config.py, errors.py, logging.py, providers.py, security.py)
│   │   ├── db/ (base.py, session.py)
│   │   ├── models/ (user.py, agent.py)
│   │   ├── schemas/ (agent.py, auth.py, error.py, health.py, user.py)
│   │   ├── services/ (agent.py, auth.py, health.py)
│   │   └── main.py
│   ├── tests/ (conftest.py, test_health.py, test_database.py, test_auth.py, test_agents.py)
│   └── pyproject.toml
├── frontend/
│   └── src/
│       ├── app/
│       │   ├── api/ (auth/{register,login,logout,me}, agents, agents/[id])
│       │   ├── agents/ (page.tsx, new/page.tsx, [id]/page.tsx)
│       │   ├── login/page.tsx
│       │   └── page.tsx
│       ├── components/ (agents/, auth/, dashboard/, layout/, ui/)
│       ├── lib/ (api-client.ts, config.ts, navigation.ts, providers.ts, server/backend.ts, utils.ts)
│       └── types/ (agent.ts, navigation.ts)
├── docs/ (PRD.md, ARCHITECTURE.md, ROADMAP.md, DEVELOPMENT.md)
├── .env.example
├── .gitignore
└── README.md
```

## Quick Start

1. Configure `.env` from `.env.example` (generate a >= 32-char `AGENTFLOW_JWT_SECRET_KEY`).
2. Start PostgreSQL 15+ and run `alembic upgrade head` in `backend/`.
3. Run backend: `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
4. Run frontend: `cd frontend && npm install && npm run dev`.
5. Open `http://localhost:3000/login` to register/sign in, then manage agents at `http://localhost:3000/agents`.

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for full Windows PostgreSQL setup, migration commands, BFF cookie configuration, and testing instructions.
