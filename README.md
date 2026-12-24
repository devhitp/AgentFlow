# AgentFlow

**AI Agent Management and Orchestration Platform**

AgentFlow is an AI engineering platform designed to help developers and teams create, configure, execute, monitor, and evaluate intelligent AI agents and multi-agent workflows.

## Vision

Modern AI systems are evolving beyond single-prompt chat interfaces into stateful, tool-using, multi-agent systems. AgentFlow aims to provide a reliable, observable, and developer-first control plane for building and operating those workflows end to end — starting with a clean, modular foundation and scaling toward local LLM inference, graph-based orchestration, persistent memory, and systematic evaluation.

## Current Development Status

**Sprint 0 — Project Foundation (Complete)**

Implemented in Sprint 0:
- Monorepo layout separating `frontend/`, `backend/`, and `docs/`.
- FastAPI backend foundation with typed Pydantic environment configuration, modular API/core/schema/service packages, centralized JSON error handling, `GET /health`, and automated Pytest verification.
- Next.js (App Router) + TypeScript + Tailwind CSS + shadcn/ui frontend foundation with a responsive application shell and honest overview dashboard placeholders.
- Core product, architecture, roadmap, and development documentation.

Explicitly deferred to later sprints (not implemented in Sprint 0):
- Authentication & authorization
- Database persistence (PostgreSQL / pgvector)
- LLM inference & provider integration (Ollama)
- Multi-agent orchestration (LangGraph)
- Background queues (Redis / Celery)
- Containerization (Docker)

## Technology Stack

### Current (Sprint 0)

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js (App Router), TypeScript, Tailwind CSS, shadcn/ui, Lucide Icons |
| Backend | Python 3.11+, FastAPI, Pydantic / pydantic-settings, Uvicorn, Pytest, Ruff |

### Planned Architecture

- **Orchestration:** LangGraph
- **Local LLM Inference:** Ollama
- **Persistence & Vector Search:** PostgreSQL + pgvector
- **Async Execution & Queues:** Redis + Celery
- **Deployment & Runtime:** Docker

## Repository Structure

```text
AgentFlow/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── routes/
│   │   │   │   └── health.py      # GET /health endpoint
│   │   │   └── router.py          # API router registration
│   │   ├── core/
│   │   │   ├── config.py          # Pydantic environment settings
│   │   │   ├── errors.py          # Domain errors & JSON exception handlers
│   │   │   └── logging.py         # Logging configuration
│   │   ├── schemas/
│   │   │   ├── error.py           # Standard error response models
│   │   │   └── health.py          # Health response model
│   │   ├── services/
│   │   │   └── health.py          # Health status assembly logic
│   │   └── main.py                # FastAPI app factory & lifespan
│   ├── tests/
│   │   ├── conftest.py            # Shared Pytest fixtures
│   │   └── test_health.py         # Health, error, and config tests
│   └── pyproject.toml             # Dependencies, Pytest, and Ruff config
├── frontend/
│   ├── src/
│   │   ├── app/                   # Next.js App Router pages and styles
│   │   ├── components/
│   │   │   ├── dashboard/         # Overview cards and activity placeholders
│   │   │   ├── layout/            # App shell, sidebar, and top navigation bar
│   │   │   └── ui/                # Reusable shadcn/ui primitives
│   │   ├── lib/                   # Shared utilities and config
│   │   └── types/                 # TypeScript domain & navigation types
│   ├── components.json            # shadcn/ui configuration
│   ├── next.config.ts
│   ├── package.json
│   └── tsconfig.json
├── docs/
│   ├── PRD.md                     # Product requirements document
│   ├── ARCHITECTURE.md            # System architecture & future design
│   ├── ROADMAP.md                 # Sprint 0–11 delivery roadmap
│   └── DEVELOPMENT.md             # Setup, testing, and coding standards
├── .env.example                   # Placeholder environment variables
├── .gitignore
└── README.md
```

## Local Setup

### Prerequisites

- **Node.js** 20+ (with `npm`)
- **Python** 3.11+

### 1. Configure Environment

Copy the example environment file (contains placeholder defaults only):

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

### 2. Run the Backend

```bash
cd backend
python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

pip install -e ".[dev]"
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify the health endpoint:

```bash
curl http://127.0.0.1:8000/health
```

Interactive OpenAPI documentation is available at `http://127.0.0.1:8000/docs`.

### 3. Run the Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000` in your browser.

### 4. Run Checks & Tests

```bash
# Backend
cd backend
pytest
ruff check .

# Frontend
cd frontend
npm run lint
npm run typecheck
npm run build
```

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for full contributor guidelines, [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for system design, [docs/PRD.md](docs/PRD.md) for product requirements, and [docs/ROADMAP.md](docs/ROADMAP.md) for the Sprint 0–11 plan.
