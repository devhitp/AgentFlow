# AgentFlow — Deployment & Operations Guide

> **Note:** Docker is not installed in the local development machine where V1.0 was prepared. The Dockerfiles and `docker-compose.yml` are ready for container hosts and CI runners, while native Windows PowerShell + PostgreSQL 19 deployment is documented below.

## 1. Architecture Overview

| Service | Runtime | Port | Notes |
| --- | --- | --- | --- |
| **PostgreSQL + pgvector** | PostgreSQL 17/19 + `vector` extension | `5432` | Primary store, durable job queues, LangGraph checkpoints, HNSW vector index. |
| **Backend API** | FastAPI + Uvicorn | `8000` | Stateless REST API (`/health`, `/ready`, `/api/v1/*`). |
| **Background Worker** | `python -m app.worker` | — | Claims durable workflow & evaluation jobs via `FOR UPDATE SKIP LOCKED`, heartbeats, lease recovery. |
| **Frontend Console** | Next.js 16 (Node 22) | `3000` | App Router UI + HttpOnly cookie BFF proxy. |
| **Local LLM (Optional)** | Ollama | `11434` | Local inference & embeddings (`phi3:mini`, `nomic-embed-text`). |

## 2. Production Configuration Checklist

Set via environment variables (never commit `.env`):

- `AGENTFLOW_ENVIRONMENT=production`
- `AGENTFLOW_DEBUG=false` (enforced fail-closed at startup)
- `AGENTFLOW_DATABASE_URL=postgresql+asyncpg://<user>:<pass>@<host>:5432/<db>` (SQLite is rejected outside `environment=test`)
- `AGENTFLOW_JWT_SECRET_KEY=<32+ random bytes>` (placeholder strings are rejected in production)
- `AGENTFLOW_ALLOW_REGISTRATION=true|false` (public registration switch; default `true` in development, must be `false` in production)
- `AGENTFLOW_CORS_ORIGINS=https://your-domain.example` (wildcard `*` and empty values are rejected in production)
- `AGENTFLOW_LOG_FORMAT=json`
- `AGENTFLOW_REQUIRE_PGVECTOR_FOR_READINESS=true`
- `AGENTFLOW_ADMIN_EMAILS=admin@your-domain.example`
- `AGENTFLOW_API_BASE_URL=http://api:8000` (frontend server-side BFF target)

### Connection Pool Sizing

Default per process: `pool_size=5`, `max_overflow=10`, `pool_timeout=30s`, `pool_recycle=1800s`.
Ensure `(api_replicas + worker_replicas) * (pool_size + max_overflow) < PostgreSQL max_connections`.

## 3. Database Migration, Backup & Rollback

### Upgrade
```powershell
Set-Location backend
.\.venv\Scripts\alembic.exe upgrade head
```

### Backup (PostgreSQL)
```bash
pg_dump --format=custom --file=agentflow_$(date +%Y%m%d_%H%M%S).dump "$DATABASE_URL"
```

### Restore
```bash
pg_restore --clean --if-exists --dbname="$DATABASE_URL" agentflow_YYYYMMDD_HHMMSS.dump
```

### Rollback Safety
Migrations `0007`, `0009`, `0010`, and `0011` include **data-safe downgrade preflight checks** that raise explicit errors rather than silently deleting or corrupting incompatible rows (e.g., `supervisor` nodes, `organizations`, `audit_logs`, or evaluation records). Always take a `pg_dump` backup before downgrading.

## 4. Worker Operations

- Start one or more independent worker processes: `python -m app.worker`
- Graceful shutdown: send `SIGTERM` / `SIGINT`; in-flight evaluation jobs are cancelled safely and requeued without inflating `processed` counters.
- Recovery: workers automatically recover expired leases using `FOR UPDATE SKIP LOCKED` on PostgreSQL (both workflow and evaluation queues).

## 5. Health & Observability

- **Liveness:** `GET /health`
- **Readiness:** `GET /ready` (checks DB ping, required tables, optional pgvector extension)
- **Operational metrics (Admin):** `GET /api/v1/operations/metrics` (`metrics_scope: "process_local"` for in-memory counters + live DB-backed `queue`, `workflows`, `evaluation_db`, and `workers` sections).
- **Prometheus:** `GET /api/v1/operations/metrics/prometheus` (includes `agentflow_provider_latency_ms_avg`).

## 6. Container Deployment (`docker compose`)

```bash
cp .env.example .env
# Edit .env with strong generated secrets and explicit CORS origins
docker compose up -d --build
docker compose exec api alembic upgrade head
```

For public exposure, terminate TLS with a reverse proxy (Caddy, Nginx, or cloud load balancer) forwarding to `127.0.0.1:3000` (and keep port `8000` internal to the frontend BFF whenever possible).

## 7. Remaining Manual Steps for Cloud Hosting

- Provision PostgreSQL with `pgvector` (or self-host via `pgvector/pgvector:pg17`).
- Inject secrets via your host's secret manager (GitHub Secrets, Fly/Render/Railway env vars, or Vault).
- Configure DNS and TLS certificates.
- Schedule automated daily `pg_dump` backups and verify periodic restores.
