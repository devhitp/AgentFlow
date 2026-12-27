# AgentFlow V1.0.0 — GitHub Release Draft

## Status

- Tag `v1.0.0`: NOT FOUND (local or remote)
- GitHub Release `v1.0.0`: NOT FOUND
- Target commit: b8e2a0b90f19dcfff0958a66750fffe75c085b2b

**No duplicates will be created. Awaiting explicit approval before tag/release creation.**

## Release Title

AgentFlow V1.0.0

## Tag

v1.0.0

## Target Commit

b8e2a0b90f19dcfff0958a66750fffe75c085b2b

## Release Description

### Product Overview

AgentFlow is an AI Agent Management and Orchestration Platform. It enables creation, configuration, execution, monitoring, governance, and evaluation of intelligent AI agents and multi-agent workflows — powered locally by Ollama, LangGraph, and PostgreSQL + pgvector.

### Major Features

- **Agent Registry & Execution**: Owner-scoped agents, Ollama provider integration, bounded tool calling, persistent execution history
- **Multi-Agent Orchestration**: Visual React Flow builder, sequential DAGs, conditional routing, parallel fan-out/fan-in, supervisor delegation, human-in-the-loop approvals, bounded retries
- **Advanced RAG & Memory**: PDF/TXT/MD/CSV/JSON/HTML ingestion, pgvector semantic search, hybrid retrieval (RRF), optional reranking, RAG evaluation metrics
- **Evaluation & Benchmarking**: 12 deterministic evaluators, optional LLM judge, immutable snapshots, regression comparisons
- **Enterprise Governance**: Organizations, RBAC (owner/admin/developer/viewer), tenant isolation, quotas, audit logs
- **Observability**: Structured JSON logging, X-Request-ID correlation, Prometheus metrics, health/readiness endpoints

### Security Improvements

- Argon2id password hashing with complexity requirements
- JWT HS256 with revocation (per-token + per-user sentinel)
- CSRF protection (HMAC-SHA256 double-submit)
- Fail-closed production configuration
- Composite owner-scoped foreign keys
- Append-only audit log trigger
- In-memory rate limiting with bounded memory
- Prompt injection defenses (XML delimiters, breakout escaping)
- No eval/exec in routing DSL

### Deployment

- Docker Compose (PostgreSQL + pgvector)
- Local-first single-machine topology
- Cloudflare Quick Tunnel (temporary public access)
- Backup script with SHA-256 verification
- Operations runbook

### Testing Evidence

- Backend: 199 tests (187 passed + 12 skipped default; 12 passed PostgreSQL integration run)
- Frontend: 48/48 passed
- Migration 0012 applied to live database (31 tables)
- Independent security review: PASS
- Independent pre-commit review: PASS

### Known Limitations

- In-memory rate limiting (per-process)
- No progressive login lockout
- No idle/sliding session timeout
- No PostgreSQL RLS
- No refresh-token rotation
- Worker healthcheck is liveness-only
- Cloudflare Quick Tunnel is temporary
- Single-machine deployment
- Automated backup scheduling not active

### Deferred Functionality

- Redis-based distributed rate limiting (V1.1)
- Stronger worker readiness (V1.1)
- PostgreSQL RLS (long-term)
- Refresh-token rotation (long-term)
- Multi-instance deployment (long-term)

## Exact GitHub CLI Command (for approval)

```bash
gh release create v1.0.0 \
  --title "AgentFlow V1.0.0" \
  --notes-file docs/PORTFOLIO_FINALIZATION/GITHUB_RELEASE_DRAFT.md \
  --target b8e2a0b90f19dcfff0958a66750fffe75c085b2b
```

**Awaiting explicit approval before execution.**

## Approval Gate

Do not create tag or release without explicit user approval.
```