# AgentFlow

**AI Agent Management and Orchestration Platform**

AgentFlow is an AI engineering platform designed to help developers and teams create, configure, execute, monitor, and evaluate intelligent AI agents and multi-agent workflows.

## Vision

Modern AI systems are evolving beyond single-prompt chat interfaces into stateful, tool-using, multi-agent systems. AgentFlow aims to provide a reliable, observable, and developer-first control plane for building and operating those workflows end to end — starting with a clean, modular foundation and scaling toward local LLM inference, graph-based orchestration, persistent memory, and systematic evaluation.

## Current Development Status

**Sprint 1 — Database & Authentication Foundation (Implemented)**

Implemented across Sprint 0 & Sprint 1:
- Monorepo layout separating `frontend/`, `backend/`, and `docs/`.
- FastAPI backend foundation with typed Pydantic environment configuration (`AGENTFLOW_` prefix), centralized JSON error handling (with sensitive field redaction), `GET /health`, and Ruff formatting/linting.
- PostgreSQL persistence layer built on SQLAlchemy 2.x async (`asyncpg`), explicit constraint naming conventions, managed session/transaction lifecycle, and Alembic migrations (`0001_create_users_table`).
- `User` ORM model with UUID primary key, unique indexed lowercase email, Argon2id `hashed_password`, `is_active`, and timezone-aware timestamps.
- Authentication API under `/api/v1/auth/`:
  - `POST /api/v1/auth/register` — validates input, hashes passwords with Argon2id, enforces uniqueness, returns safe public user profile.
  - `POST /api/v1/auth/login` — verifies credentials (generic 401 on failure), issues signed JWT access tokens (`sub`, `jti`, `type`, `iss`, `iat`, `exp`).
  - `GET /api/v1/auth/me` — protected bearer-token endpoint returning the authenticated user's public profile.
- Next.js (App Router) + TypeScript + Tailwind CSS + shadcn/ui frontend shell and honest overview dashboard placeholders.

Explicitly deferred to later sprints:
- Refresh-token rotation (designed for easy extension via `type` and `jti` claims)
- Vector storage (`pgvector`)
- Agent registry CRUD & frontend auth UI wiring
- LLM inference & provider integration (Ollama)
- Multi-agent orchestration (LangGraph)
- Background queues (Redis / Celery)
- Containerization (Docker)

## Technology Stack

### Current (Sprint 1)

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js (App Router), TypeScript, Tailwind CSS, shadcn/ui, Lucide Icons |
| Backend | Python 3.11+, FastAPI, Pydantic / pydantic-settings, SQLAlchemy 2.x Async, asyncpg, Alembic, PyJWT, argon2-cffi, Uvicorn |
| Testing & QA | Pytest, pytest-asyncio, httpx2, aiosqlite (isolated fallback), Ruff |
| Database | PostgreSQL |

### Planned Architecture

- **Vector Search:** pgvector
- **Orchestration:** LangGraph
- **Local LLM Inference:** Ollama
- **Async Execution & Queues:** Redis + Celery
- **Deployment & Runtime:** Docker

## Repository Structure

```text
AgentFlow/
├── backend/
│   ├── alembic/
│   │   ├── env.py                 # Async Alembic runner loading Settings
│   │   ├── script.py.mako
│   │   └── versions/
│   │       └── 0001_create_users_table.py
│   ├── alembic.ini
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py            # DB session, AuthService, CurrentUser deps
│   │   │   ├── router.py          # /health and /api/v1/* router registry
│   │   │   └── routes/
│   │   │       ├── auth.py        # /api/v1/auth/{register,login,me}
│   │   │       └── health.py      # GET /health endpoint
│   │   ├── core/
│   │   │   ├── config.py          # Pydantic environment settings (AGENTFLOW_*)
│   │   │   ├── errors.py          # AppError, handlers, validation redaction
│   │   │   ├── logging.py         # Logging configuration
│   │   │   └── security.py        # Argon2id hashing & PyJWT access tokens
│   │   ├── db/
│   │   │   ├── base.py            # DeclarativeBase & naming conventions
│   │   │   └── session.py         # DatabaseManager (async engine & sessions)
│   │   ├── models/
│   │   │   ├── __init__.py        # Exports Base & models for Alembic
│   │   │   └── user.py            # User SQLAlchemy model
│   │   ├── schemas/
│   │   │   ├── auth.py            # Register, Login, TokenResponse
│   │   │   ├── error.py           # Standard error response models
│   │   │   ├── health.py          # Health response model
│   │   │   └── user.py            # Public UserResponse
│   │   ├── services/
│   │   │   ├── auth.py            # AuthService business logic
│   │   │   └── health.py          # Health status assembly logic
│   │   └── main.py                # FastAPI app factory & lifespan
│   ├── tests/
│   │   ├── conftest.py            # Isolated DB & HTTP test fixtures
│   │   ├── test_auth.py           # Registration, login, /me, JWT tests
│   │   ├── test_database.py       # Session, User model, Alembic SQL tests
│   │   └── test_health.py         # Health, error, and config tests
│   └── pyproject.toml
├── frontend/                      # Next.js App Router dashboard foundation
├── docs/
│   ├── PRD.md                     # Product requirements document
│   ├── ARCHITECTURE.md            # System architecture, DB & auth flow
│   ├── ROADMAP.md                 # Sprint 0–11 delivery roadmap
│   └── DEVELOPMENT.md             # Setup, PostgreSQL, migrations & testing
├── .env.example                   # Placeholder environment variables
├── .gitignore
└── README.md
```

## Local Setup

### Prerequisites

- **Node.js** 20+ (with `npm`)
- **Python** 3.11+
- **PostgreSQL** 15+ (see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for Windows setup without Docker)

### 1. Configure Environment

Copy the example environment file and replace the placeholder database URL and JWT secret key:

```powershell
Copy-Item .env.example .env
```

Generate a strong JWT secret (at least 32 characters):

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 2. Install Backend Dependencies & Run Migrations

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Linux / macOS:      source .venv/bin/activate

pip install -e ".[dev]"
alembic upgrade head
```

### 3. Run the Backend

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/health`
- OpenAPI docs: `http://127.0.0.1:8000/docs`
- Auth endpoints: `/api/v1/auth/register`, `/api/v1/auth/login`, `/api/v1/auth/me`

### 4. Run Checks & Tests

```bash
# Backend (uses isolated SQLite test DB unless AGENTFLOW_TEST_DATABASE_URL is set)
cd backend
pytest
ruff check .
ruff format --check .

# Frontend
cd frontend
npm run lint
npm run typecheck
npm run build
```

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for complete local PostgreSQL setup on Windows, migration workflows, and testing instructions.
