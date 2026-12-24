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

## 3. Local Ollama Setup & Tool-Calling Compatibility

1. Install Ollama from [ollama.com/download](https://ollama.com/download) and ensure `ollama serve` is running.
2. Inspect installed models and capabilities:
   ```powershell
   curl.exe http://127.0.0.1:11434/api/tags
   ```
3. Normal chat inference works with `phi3:mini` (`capabilities: ["completion"]`).
4. **Tool-calling compatibility:** Neither `phi3:mini` nor `moondream:latest` advertises the `tools` capability in Ollama. To test live model-initiated tool calling manually (AgentFlow never auto-downloads models), pull a tool-capable local model such as:
   ```powershell
   ollama pull qwen2.5:3b
   # or
   ollama pull llama3.2:3b
   ```
   Then select that model on your agent configuration, enable `calculator` and/or `current_datetime` under **Authorized Tools**, and run a prompt in the Playground (e.g., *"What is (14 * 8) + 25 and what is the current UTC time?"*).

## 4. Built-in Tools & Safety Limits

Built-in tools are registered explicitly in `backend/app/tools/registry.py`:
- `calculator`: AST-based arithmetic (`+`, `-`, `*`, `/`, `%`, parentheses). No `eval`/`exec`.
- `current_datetime`: Returns server UTC date/time in ISO-8601 format.

Configure server-enforced bounds in `.env`:
```env
AGENTFLOW_TOOL_MAX_ROUNDS=5
AGENTFLOW_TOOL_MAX_CALLS_PER_EXECUTION=10
AGENTFLOW_TOOL_DEFAULT_TIMEOUT_SECONDS=5
AGENTFLOW_TOOL_MAX_ARGUMENT_BYTES=8192
AGENTFLOW_TOOL_MAX_OUTPUT_BYTES=8192
AGENTFLOW_TOOL_MAX_CONTEXT_BYTES=32768
```

## 5. Running Locally

```powershell
# Backend (from backend/)
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Frontend (from frontend/)
npm install
npm run dev
```

## 6. Testing & Migrations

```powershell
# Backend (deterministic mocked provider tests; no live Ollama needed)
cd backend
pytest -v
ruff check .
ruff format --check .
pip check

# Alembic migrations
alembic upgrade head          # Apply 0001 -> 0002 -> 0003 -> 0004
alembic downgrade -1          # Roll back one revision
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
