# AgentFlow — Development Guide

## 1. Prerequisites

- **Node.js** `20+` (LTS recommended) and **npm** `10+`
- **Python** `3.11+`
- **PostgreSQL** `15+` (local native install on Windows supported without Docker)
- **Git** `2.40+`

## 2. Installing & Configuring PostgreSQL Locally on Windows (Without Docker)

1. Download the official Windows installer from [postgresql.org/download/windows](https://www.postgresql.org/download/windows/) (EnterpriseDB installer, PostgreSQL 15/16/17).
2. During installation:
   - Keep the default port `5432` (or note your chosen port).
   - Set a strong password for the `postgres` superuser.
   - Install `psql` Command Line Tools (enabled by default).
3. Add PostgreSQL `bin` directory to your `PATH` if not already present (for example `C:\Program Files\PostgreSQL\17\bin`), then open a new PowerShell terminal and verify:
   ```powershell
   psql --version
   Get-Service -Name "postgresql*"
   ```
4. Connect as `postgres` and create the local application role, development database, and optional test database:
   ```powershell
   psql -U postgres -h 127.0.0.1
   ```
   ```sql
   CREATE ROLE agentflow_user WITH LOGIN PASSWORD 'choose-a-strong-local-password';
   CREATE DATABASE agentflow OWNER agentflow_user;
   CREATE DATABASE agentflow_test OWNER agentflow_user;
   \q
   ```
5. Verify connectivity with the new role:
   ```powershell
   psql -U agentflow_user -h 127.0.0.1 -d agentflow -c "SELECT version();"
   ```

## 3. Environment Setup

Copy `.env.example` at the repository root to `.env`:

```powershell
# Windows PowerShell
Copy-Item .env.example .env

# macOS / Linux
cp .env.example .env
```

Update `.env` with your local values:
- `AGENTFLOW_DATABASE_URL`: `postgresql+asyncpg://agentflow_user:<password>@127.0.0.1:5432/agentflow`
- `AGENTFLOW_JWT_SECRET_KEY`: generate with:
  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```

All backend variables use the `AGENTFLOW_` prefix and are validated by `backend/app/core/config.py`. Never commit `.env` files, credentials, or tokens.

## 4. Local Development

### Backend (`backend/`)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -e ".[dev]"

# Apply database migrations
alembic upgrade head

# Start API server with hot reload
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Alembic Migration Commands

Run from `backend/`:

```bash
# Apply all pending migrations
alembic upgrade head

# Roll back one migration
alembic downgrade -1

# Inspect current revision and history
alembic current
alembic history

# Preview PostgreSQL SQL without connecting to a live DB
alembic upgrade head --sql

# Autogenerate a new revision after changing models
alembic revision --autogenerate -m "describe change"
```

### Trying the Authentication Endpoints

```powershell
# 1. Health check
curl.exe http://127.0.0.1:8000/health

# 2. Register a user
curl.exe -X POST http://127.0.0.1:8000/api/v1/auth/register `
  -H "Content-Type: application/json" `
  -d '{"email":"dev@example.com","password":"StrongPassword123!"}'

# 3. Log in and retrieve JWT access token
curl.exe -X POST http://127.0.0.1:8000/api/v1/auth/login `
  -H "Content-Type: application/json" `
  -d '{"email":"dev@example.com","password":"StrongPassword123!"}'

# 4. Call the protected /me endpoint
curl.exe http://127.0.0.1:8000/api/v1/auth/me `
  -H "Authorization: Bearer <access_token>"
```

### Frontend (`frontend/`)

```bash
cd frontend
npm install
npm run dev
```

Application URL: `http://localhost:3000`

## 5. Testing & Quality Checks

### Test Database Configuration

- By default, `pytest` creates a temporary, isolated SQLite (`aiosqlite`) database per test and deletes it afterwards, so tests never touch development or production data.
- To run the exact same test suite against a live PostgreSQL test database, set `AGENTFLOW_TEST_DATABASE_URL`:
  ```powershell
  $env:AGENTFLOW_TEST_DATABASE_URL="postgresql+asyncpg://agentflow_user:<password>@127.0.0.1:5432/agentflow_test"
  pytest
  ```
  (Never point `AGENTFLOW_TEST_DATABASE_URL` at your development or production database — the test fixture drops and recreates tables for isolation.)

### Backend Checks

```bash
cd backend
pytest -v
ruff check .
ruff format --check .
```

### Frontend Checks

```bash
cd frontend
npm run lint
npm run typecheck
npm run build
```

## 6. Coding Standards

- Use full type annotations across functions, methods, SQLAlchemy models, and Pydantic schemas.
- Keep route handlers thin: validate via Pydantic, inject `AuthService` / `CurrentUser` / `DbSession` from `app/api/deps.py`, and delegate business logic to `app/services/`.
- Raise `AppError` for expected domain/auth errors to preserve the uniform `{ "error": { "code", "message", "details?" } }` envelope.
- Never log passwords, hashes, JWTs, or secret configuration values.
- Use `create_app(settings=...)` in tests for complete isolation.
- Follow `ruff` rules in `backend/pyproject.toml` and `eslint`/`tsc --noEmit` in `frontend/`.

## 7. Git Conventions

Use concise [Conventional Commits](https://www.conventionalcommits.org/):
- `feat:` new user-facing capability
- `fix:` bug fix
- `chore:` tooling, scaffolding, dependency or maintenance changes
- `docs:` documentation updates
- `refactor:` internal restructuring without behavior changes
- `test:` test additions or updates
