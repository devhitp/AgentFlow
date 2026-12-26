# AgentFlow v1.0.0 — Release Notes

**Release Date:** 2026-12-26  
**Branch:** `master`

AgentFlow `v1.0.0` completes the 17-sprint roadmap (`Sprint 0`–`Sprint 16`), delivering a modular, local-first AI Agent Management and Orchestration Platform.

## Highlights

- **Multi-Agent Orchestration (LangGraph):** Sequential chains, conditional routing DSL, human-in-the-loop `approval` checkpoints with resume/reject, **parallel fan-out / fan-in** with state reducers, **supervisor-worker delegation** (`auto` JSON & deterministic `round_robin`, allowlist enforcement, loop detection, child `WorkflowStep` lineage), bounded node retries/timeouts, and `allowed_tools` narrowing (`0010`).
- **Advanced Knowledge & RAG Intelligence:** Safe extraction for PDF, TXT, Markdown, **CSV, JSON, and HTML** (`<script>`/`<style>` stripped), PostgreSQL `pgvector` semantic search, dialect-safe lexical keyword search, **RRF hybrid retrieval** with honest fallback diagnostics, optional `LexicalOverlapReranker`, and deterministic RAG evaluation metrics (`P@K`, `R@K`, `MRR`, lexical grounding estimates).
- **Agent Evaluation & Benchmarking:** Immutable config/data snapshots, 12 deterministic evaluators + optional Ollama LLM judge, isolated `run_agent_isolated()` execution, durable `evaluation_jobs` queue, regression comparison, self-comparison & non-terminal guards, and `/evaluations` UI.
- **Enterprise Governance & RBAC:** `organizations`, `organization_members`, and append-only sanitized `audit_logs` (`0011`), explicit role permission matrix (`owner`/`admin`/`developer`/`viewer`), uniform `404` tenant isolation, last-owner protection, usage/quota dashboard, and `/governance` UI.
- **Durable Execution & Observability:** Async `202` enqueue, DB-backed queues with `FOR UPDATE SKIP LOCKED` lease recovery across **both** workflow and evaluation queues, structured JSON/console logging with `X-Request-ID`, Prometheus metrics (`agentflow_provider_latency_ms_avg`), explicit `metrics_scope: "process_local"` labeling alongside DB-backed `evaluation_db` counters, and `/operations` dashboard.
- **Production Operations & CI:** GitHub Actions CI (`.github/workflows/ci.yml`), multi-stage non-root Dockerfiles, `docker-compose.yml` (zero hardcoded secrets), fail-closed production `Settings` validation, and `docs/DEPLOYMENT.md`.

## Known Limitations & Honest Notes

- **Live PostgreSQL 19 tests:** `AGENTFLOW_TEST_DATABASE_URL` was not configured in the automated release shell; run `pytest -v -m postgres` in your configured PostgreSQL 19 + pgvector shell to verify migrations `0010` and `0011` live.
- **Container builds:** Docker is not installed locally; Dockerfiles and `docker-compose.yml` were authored and reviewed but not built on this machine.
- **Deferred items:** Safe regex evaluator (`regex_match` remains rejected to avoid ReDoS), isolated workflow evaluation execution (`400 workflow_eval_unsupported`), frontend evaluation suite edit UI (`PATCH /suites/{id}` exists in backend), and pre-existing `MODULE_TYPELESS_PACKAGE_JSON` warning in `node --test`.
