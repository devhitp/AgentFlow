# AgentFlow — Development Guide

## 1. Prerequisites

- **Node.js** `20+` and **npm** `10+`
- **Python** `3.11+`
- **PostgreSQL** `15+` (native Windows install supported without Docker)
- **Git** `2.40+`

## 2. Installing & Configuring PostgreSQL Locally on Windows (Without Docker)

1. Download PostgreSQL 15/16/17 from [postgresql.org/download/windows](https://www.postgresql.org/download/windows/).
2. Keep port `5432`, set a strong `postgres` superuser password, and include Command Line Tools (`psql`).
3. Ensure `C:\Program Files\PostgreSQL\<version>\bin` is on your `PATH`, then verify:
   ```powershell
   psql --version
   Get-Service -Name "postgresql*"
   ```
4. Create the local application role and databases:
   ```sql
   CREATE ROLE agentflow_user WITH LOGIN PASSWORD 'choose-a-strong-local-password';
   CREATE DATABASE agentflow OWNER agentflow_user;
   CREATE DATABASE agentflow_test OWNER agentflow_user;
   ```

## 3. Environment Setup

Copy `.env.example` to `.env` at the repository root and replace placeholder values:

```powershell
Copy-Item .env.example .env
```

Key backend variables (`AGENTFLOW_` prefix):
- `AGENTFLOW_DATABASE_URL`: `postgresql+asyncpg://agentflow_user:<password>@127.0.0.1:5432/agentflow`
- `AGENTFLOW_JWT_SECRET_KEY`: random secret >= 32 chars (`python -c "import secrets; print(secrets.token_urlsafe(48))"`)
- `AGENTFLOW_JWT_ALGORITHM`: `HS256` (default)
- `AGENTFLOW_ACCESS_TOKEN_EXPIRE_MINUTES`: `30` (default)

Optional frontend server-only BFF variables (set in `frontend/.env.local` if needed):
- `BACKEND_API_URL`: FastAPI base URL used by Next.js route handlers (defaults to `NEXT_PUBLIC_API_BASE_URL` or `http://127.0.0.1:8000`).
- `COOKIE_SECURE`: defaults to `true` when `NODE_ENV=production` and `false` in dev. Set `COOKIE_SECURE=false` only when running `next start` locally over plain HTTP.

## 4. Running Locally

### Backend (`backend/`)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Frontend (`frontend/`)

```powershell
cd frontend
npm install
npm run dev
```

Visit:
- `http://localhost:3000/` — Dashboard overview
- `http://localhost:3000/login` — Register / Sign in (HttpOnly session cookie)
- `http://localhost:3000/agents` — Agent listing & management

## 5. Migrations (`backend/`)

```bash
alembic upgrade head          # Apply all migrations (0001 -> 0002)
alembic downgrade -1          # Roll back one revision
alembic current               # Show current revision
alembic history               # List migration history
alembic upgrade head --sql    # Preview PostgreSQL DDL offline
```

## 6. Testing & Quality Checks

### Backend
Tests use an isolated temporary SQLite DB by default, or PostgreSQL when `AGENTFLOW_TEST_DATABASE_URL` is set:

```powershell
cd backend
# Optional PostgreSQL test DB (never point at dev/prod!)
# $env:AGENTFLOW_TEST_DATABASE_URL="postgresql+asyncpg://agentflow_user:<pw>@127.0.0.1:5432/agentflow_test"
pytest -v
ruff check .
ruff format --check .
```

### Frontend
```powershell
cd frontend
npm run lint
npm run typecheck
npm run build
```

## 7. Git Repository

Official remote: `https://github.com/devhitp/AgentFlow.git` (`master` branch).
Never force-push or commit `.env` files, credentials, or build artifacts.
