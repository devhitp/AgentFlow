# AgentFlow — Development Guide

## 1. Prerequisites

- **Node.js** `20+` and **npm** `10+`
- **Python** `3.11+`
- **PostgreSQL** `15+` (native Windows install without Docker supported)
- **Ollama** (for live local LLM inference)
- **Git** `2.40+`

## 2. Local PostgreSQL & pgvector Setup on Windows (Without Docker)

1. Install PostgreSQL 15/16/17 from [postgresql.org/download/windows](https://www.postgresql.org/download/windows/) (keep port `5432`, include `psql`).
2. Install the `pgvector` extension for your PostgreSQL version, then create role, databases, and enable the extension:
   ```sql
   CREATE ROLE agentflow_user WITH LOGIN PASSWORD 'choose-a-strong-local-password';
   CREATE DATABASE agentflow OWNER agentflow_user;
   CREATE DATABASE agentflow_test OWNER agentflow_user;
   \c agentflow
   CREATE EXTENSION IF NOT EXISTS vector;
   \c agentflow_test
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
3. Set `AGENTFLOW_DATABASE_URL` in `.env` and run `alembic upgrade head` inside `backend/`.

## 2.1 Optional Local Embedding Model (Ollama)

Document ingestion and semantic search default to `nomic-embed-text` (`768` dimensions). AgentFlow **never** downloads models automatically. To enable live local embeddings:

```powershell
ollama pull nomic-embed-text
```

Changing `AGENTFLOW_OLLAMA_EMBEDDING_MODEL` or `AGENTFLOW_EMBEDDING_DIMENSIONS` requires re-ingesting documents so stored vectors remain compatible.

## 3. Running Locally

```powershell
# Backend (from backend/)
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head          # Applies 0001 -> 0002 -> 0003 -> 0004 -> 0005 -> 0006 -> 0007 -> 0008 -> 0009
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Background Worker (separate terminal, from backend/) — REQUIRED for queued workflows & evaluations
python -m app.worker
# Optional flags:
# python -m app.worker --concurrency 4 --poll-interval 0.5
# python -m app.worker --once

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
npm test
npm run build
```

To run live PostgreSQL integration tests alongside the isolated SQLite unit/API suite:
```powershell
$env:AGENTFLOW_TEST_DATABASE_URL="postgresql+asyncpg://agentflow_user:<pw>@127.0.0.1:5432/agentflow_test"
pytest -v -m postgres   # Live PostgreSQL integration suite (never skips when PG URL is set)
pytest -v               # Full suite: unit/API tests stay on isolated SQLite; postgres tests run on agentflow_test
```

### Observability & Admin Operations

- Set `AGENTFLOW_LOG_FORMAT=json` for structured single-line JSON logs (automatic when `AGENTFLOW_ENVIRONMENT=production`).
- Grant global `/api/v1/operations/{queue,workers,metrics}` access via `users.is_admin=true` or `AGENTFLOW_ADMIN_EMAILS=ops@example.com`. Leave empty for fail-closed default.
- Check liveness via `GET /health` (or `/api/v1/health`) and dependency readiness via `GET /ready` (or `/api/v1/ready`).
- View operational analytics and recent events in the frontend at `http://localhost:3000/operations`.
- In `/api/v1/operations/metrics`, in-memory counters carry `"metrics_scope": "process_local"` (API and worker processes maintain independent counters), while `queue`, `workflows`, `workers`, and `evaluation_db` are queried live from PostgreSQL.

### Evaluation Configuration (`backend/app/core/config.py`)

| Variable | Default | Min | Max | Purpose |
| --- | --- | --- | --- | --- |
| `AGENTFLOW_EVAL_MAX_CASES_PER_RUN` | `100` | `1` | `100` | Maximum active test cases permitted per evaluation run |
| `AGENTFLOW_EVAL_CASE_CONCURRENCY` | `1` | `1` | `8` | Maximum concurrent case executions per run |
| `AGENTFLOW_EVAL_CASE_TIMEOUT_SECONDS` | `120.0` | `1.0` | `600.0` | Per-case timeout applied to agent execution and LLM judge calls |
| `AGENTFLOW_EVAL_RUN_TIMEOUT_SECONDS` | `1800.0` | `10.0` | `7200.0` | Overall batch run timeout (must be `>= case_timeout`) |
| `AGENTFLOW_EVAL_JUDGE_MAX_RETRIES` | `1` | `0` | `1` | Maximum retries for transient/invalid-JSON LLM judge responses |
| `AGENTFLOW_EVAL_MAX_INPUT_BYTES` | `16384` | `256` | `65536` | Maximum UTF-8 input message size per evaluation case |
| `AGENTFLOW_EVAL_MAX_OUTPUT_BYTES` | `32768` | `256` | `262144` | Maximum UTF-8 captured agent output size per evaluation case |
