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

## 3. Local Ollama Setup

1. Install Ollama from [ollama.com/download](https://ollama.com/download).
2. Start the Ollama service (on Windows it runs in the tray automatically, or run `ollama serve`).
3. Verify it is listening:
   ```powershell
   curl.exe http://127.0.0.1:11434/api/version
   ```
4. Manually pull a small local model (AgentFlow never auto-downloads models):
   ```powershell
   ollama pull phi3:mini
   ollama list
   ```
5. Verify backend configuration in `.env`:
   ```env
   AGENTFLOW_OLLAMA_BASE_URL=http://127.0.0.1:11434
   AGENTFLOW_OLLAMA_CONNECT_TIMEOUT_SECONDS=5
   AGENTFLOW_OLLAMA_TIMEOUT_SECONDS=120
   ```

### Troubleshooting Ollama Connection Errors
- **`disconnected` / `503 provider_unavailable`:** Ensure Ollama is running (`ollama serve`) and listening on `http://127.0.0.1:11434`. Check `AGENTFLOW_OLLAMA_BASE_URL`.
- **`400 model_not_available`:** Confirm the agent's `model_name` matches an installed tag from `ollama list` (for example `phi3:mini`).
- **`504 provider_timeout`:** First model load into RAM/VRAM can take longer; increase `AGENTFLOW_OLLAMA_TIMEOUT_SECONDS` or use a smaller quantized model.

## 4. Running AgentFlow Locally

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

Open `http://localhost:3000/login` → `/agents` → configure an agent with `phi3:mini` → **Open Playground**.

## 5. Testing & Verification

### Backend
Automated tests mock Ollama HTTP calls (`httpx.MockTransport` and `FakeOllamaProvider`), so no live Ollama instance is required for CI:

```powershell
cd backend
pytest -v
ruff check .
ruff format --check .
pip check
```

To run backend tests against PostgreSQL instead of the isolated SQLite fallback:
```powershell
$env:AGENTFLOW_TEST_DATABASE_URL="postgresql+asyncpg://agentflow_user:<pw>@127.0.0.1:5432/agentflow_test"
pytest -v
```

### Frontend
```powershell
cd frontend
npm run lint
npm run typecheck
npm run build
```

## 6. Migrations (`backend/`)

```bash
alembic upgrade head          # Apply 0001 -> 0002 -> 0003
alembic downgrade -1          # Roll back one revision
alembic current
alembic history
alembic upgrade head --sql    # Preview PostgreSQL DDL offline
```
