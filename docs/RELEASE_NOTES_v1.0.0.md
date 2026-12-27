# AgentFlow V1.0.0 — Release Notes

## Overview

AgentFlow V1.0.0 is the initial release of an AI Agent Management and Orchestration Platform. It enables creation, configuration, execution, monitoring, governance, and evaluation of intelligent AI agents and multi-agent workflows — powered locally by Ollama, LangGraph, and PostgreSQL + pgvector.

## Major Features

### Agent Registry & Execution
- Owner-scoped agents with Ollama provider integration
- Bounded tool calling (calculator, current_datetime)
- Per-node allowed_tools narrowing
- Persistent execution and tool-call history

### Multi-Agent Orchestration (LangGraph)
- Visual React Flow workflow builder
- Sequential DAGs with conditional routing
- Parallel fan-out/fan-in with safe state reducers
- Supervisor-worker delegation (auto JSON & round_robin)
- Human-in-the-loop approvals
- Bounded retries and timeouts

### Advanced RAG & Memory
- Safe document ingestion (PDF, TXT, MD, CSV, JSON, HTML)
- pgvector semantic search
- Dialect-safe lexical keyword search
- RRF hybrid retrieval
- Optional local reranking
- Deterministic RAG evaluation (P@K, R@K, MRR, lexical grounding)
- Explicit persistent agent memory

### Evaluation & Benchmarking
- Immutable snapshots
- 12 deterministic evaluators + optional Ollama LLM judge
- Isolated agent execution for evaluation
- Durable evaluation queue
- Regression comparisons

### Enterprise Governance
- Organizations with RBAC (owner, admin, developer, viewer)
- Uniform 404 tenant isolation
- Last-owner protection
- Usage/quota tracking
- Append-only sanitized audit logs

### Observability & Operations
- Structured JSON/console logs with X-Request-ID
- Health, readiness, and operations metrics endpoints
- Prometheus metrics
- GitHub Actions CI
- Dockerfiles and docker-compose.yml
- Backup script with SHA-256 verification
- Operations runbook

## Security Improvements

- Argon2id password hashing with complexity requirements
- JWT HS256 with revocation (per-token + per-user sentinel)
- CSRF protection (HMAC-SHA256 double-submit)
- Fail-closed production configuration validation
- Composite owner-scoped foreign keys
- Append-only audit log trigger
- In-memory rate limiting with bounded memory
- Prompt injection defenses (XML delimiters, breakout escaping)
- No eval/exec in routing DSL

## Deployment

- Docker Compose (PostgreSQL 17 + pgvector)
- Local-first single-machine topology
- API and worker run natively (not containerized by default)
- Frontend runs via Next.js
- Cloudflare Quick Tunnel for temporary public access
- Backup script with SHA-256 verification and restore validation

## Testing Evidence

- Backend: 199 tests (187 passed + 12 skipped in default run; 12 passed in PostgreSQL integration run)
- Frontend: 48/48 passed
- Migration 0012 applied to live database (31 tables)
- Independent security review: PASS
- Independent pre-commit review: PASS

## Known Limitations

- In-memory rate limiting (per-process only)
- No progressive login lockout
- No idle/sliding session timeout
- No PostgreSQL RLS (application-level scoping)
- No refresh-token rotation (short-lived access tokens)
- Worker healthcheck is liveness-only
- Cloudflare Quick Tunnel is temporary
- Single-machine deployment
- Automated backup scheduling not active
- No open-source license currently included

## Database

- PostgreSQL 17 (Docker, pgvector/pgvector:pg17 image)
- 31 tables across migrations 0001-0012
- Native Windows PostgreSQL 19 may coexist but is not an application dependency

## Ollama Models

Required models (never auto-downloaded):
- phi3:mini (LLM for agent execution)
- nomic-embed-text (embeddings for RAG)
- moondream (optional, vision capabilities)
```