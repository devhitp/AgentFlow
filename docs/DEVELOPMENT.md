# AgentFlow — Development Guide

## 1. Prerequisites

- **Node.js** `20+` (LTS recommended) and **npm** `10+`
- **Python** `3.11+`
- **Git** `2.40+`

*(Future sprints will add optional prerequisites such as Docker and Ollama.)*

## 2. Environment Setup

Copy `.env.example` at the repository root to `.env`:

```bash
# macOS / Linux
cp .env.example .env

# Windows PowerShell
Copy-Item .env.example .env
```

All backend variables use the `AGENTFLOW_` prefix and are validated by `backend/app/core/config.py`. All browser-exposed frontend variables use the `NEXT_PUBLIC_` prefix.

Never commit `.env` files, API keys, tokens, or credentials.

## 3. Local Development

### Backend (`backend/`)

```bash
cd backend
python -m venv .venv

# Activate virtual environment:
# macOS / Linux:
source .venv/bin/activate
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1

# Install package and dev tools (editable):
pip install -e ".[dev]"

# Start API server with hot reload:
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Useful endpoints:
- Health check: `http://127.0.0.1:8000/health`
- OpenAPI docs: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

### Frontend (`frontend/`)

```bash
cd frontend
npm install
npm run dev
```

Application URL: `http://localhost:3000`

## 4. Testing & Quality Checks

Run these commands before committing changes:

### Backend

```bash
cd backend
pytest
ruff check .
ruff format --check .
```

### Frontend

```bash
cd frontend
npm run lint
npm run typecheck
npm run build
```

## 5. Coding Standards

### General
- Keep changes focused and minimal; avoid speculative abstractions.
- Never hardcode secrets or silently swallow errors.
- Keep `frontend/` and `backend/` independently runnable and maintainable.
- Update docs alongside meaningful structural or contract changes.

### Python / Backend
- Use full type annotations across functions, methods, and Pydantic models.
- Follow `ruff` rules configured in `backend/pyproject.toml` (line length 100, modern Python syntax).
- Keep route handlers thin: validate inputs via Pydantic schemas, delegate logic to `app/services/`, and raise `AppError` for expected domain failures.
- Use `create_app(settings=...)` in tests for complete isolation from global state or local `.env` files.

### TypeScript / Frontend
- Keep TypeScript `strict` mode enabled; avoid `any`.
- Prefer React Server Components by default; add `"use client"` only for interactive boundaries.
- Reuse shadcn/ui primitives in `src/components/ui/` and compose feature components under `src/components/layout/` and `src/components/dashboard/`.
- Keep styling minimal and consistent using Tailwind theme tokens and neutral palette variables.
- Never display fabricated metrics or broken interactive controls.

## 6. Git Conventions

Use concise [Conventional Commits](https://www.conventionalcommits.org/):
- `feat:` new user-facing capability
- `fix:` bug fix
- `chore:` tooling, scaffolding, dependency or maintenance changes
- `docs:` documentation updates
- `refactor:` internal restructuring without behavior changes
- `test:` test additions or updates
