# AgentFlow — Development Guide

## 1. Prerequisites

- **Node.js** `20+` and **npm** `10+`
- **Python** `3.11+`
- **PostgreSQL** `15+` (native Windows install without Docker supported)
- **Ollama** (for live local LLM inference)
- **Git** `2.40+`

## 2. Local PostgreSQL Setup on Windows (Without Docker)

1. Install PostgreSQL 15/16/17 from [postgresql.org/download/windows](https://www.postgresql.org/download/windows/) (keep port `5432`, include `psql`).
2. Create role and databases:
   ```sql
   CREATE ROLE agentflow_user WITH LOGIN PASSWORD 'choose-a-strong-local-password';
   CREATE DATABASE agentflow OWNER agentflow_user;
   CREATE DATABASE agentflow_test OWNER agentflow_user;
   ```
3. Set `AGENTFLOW_DATABASE_URL` in `.env` and run `alembic upgrade head` inside `backend/`.

## 3. Running Locally

```powershell
# Backend (from backend/)
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head          # Applies 0001 -> 0002 -> 0003 -> 0004 -> 0005
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Frontend (from frontend/)
npm install
npm run dev
```

## 4. Workflow Template & Routing Syntax

- **Allowed template variables:**
  - `{{input.message}}` — original workflow input message.
  - `{{steps.<node_key>.output}}` — output of a strict upstream ancestor agent node.
- **Allowed condition operators:** `equals`, `not_equals`, `contains`, `not_empty`.
- **Allowed condition fields:** `input.message`, `last_output`, or `steps.<node_key>.output`.
- **Fallback route:** mark exactly one outgoing edge from a branching node with `"is_default": true`.

## 5. Testing & Migrations

```powershell
# Backend (deterministic mocked provider tests; no live Ollama needed)
cd backend
pytest -v
ruff check .
ruff format --check .
pip check

# Alembic migrations
alembic upgrade head
alembic downgrade -1
alembic upgrade head --sql    # Preview PostgreSQL DDL offline

# Frontend
cd frontend
npm run lint
npm run typecheck
npm run build
```

To run backend tests against PostgreSQL instead of the isolated SQLite fallback:
```powershell
$env:AGENTFLOW_TEST_DATABASE_URL="postgresql+asyncpg://agentflow_user:<pw>@127.0.0.1:5432/agentflow_test"
pytest -v
```
