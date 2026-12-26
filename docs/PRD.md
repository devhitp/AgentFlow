# AgentFlow — Product Requirements Document (PRD)

## 1. Product Vision

AgentFlow is an AI Agent Management and Orchestration Platform for developers and AI engineers to design, execute, observe, and evaluate intelligent agents and multi-agent workflows with a local-first architecture.

## 2. Implemented Capabilities

### Sprint 0 — Foundation
- Clean monorepo separating `frontend/` and `backend/`, FastAPI `GET /health`, Next.js App Router dashboard shell.

### Sprint 1 — Database & Authentication
- Async SQLAlchemy 2.x + `asyncpg` + Alembic migrations, `User` model, Argon2id hashing, JWT auth under `/api/v1/auth/*`.

### Sprint 2 — Agent Registry
- `Agent` model (`0002_create_agents_table`), owner-scoped CRUD under `/api/v1/agents`, HttpOnly cookie BFF session bridge, `/login` and `/agents` pages.

### Sprint 3 — Local LLM Integration & Agent Execution
- Provider abstraction (`ModelProvider`) with Ollama native HTTP API, `agent_executions` (`0003`), Agent Playground (`/agents/[id]/playground`).

### Sprint 4 — Tool Calling & Agent Execution Engine
- Explicit `ToolRegistry`, safe read-only built-ins (`calculator`, `current_datetime`), `agent_tool_bindings` & `agent_execution_tool_calls` (`0004`), bounded multi-round orchestration, Authorized Tools UI.

### Sprint 5 — Multi-Agent Orchestration with LangGraph
- **FR-5.1:** Persistent DAG workflow definitions (`workflows`, `workflow_nodes`, `workflow_edges`).
- **FR-5.2:** Strict DAG validation (unique keys, single `start`, `end` reachability, no cycles/self-loops, unambiguous conditional routing, safe template syntax and ancestor-only references).
- **FR-5.3:** Real `LangGraph` `StateGraph` compilation and async execution (`ainvoke`) with JSON-serializable `WorkflowState`.
- **FR-5.4:** Safe declarative conditional routing DSL (`equals`, `not_equals`, `contains`, `not_empty`, explicit `is_default`).
- **FR-5.5:** Agent nodes delegate to `AgentExecutionService`, preserving ownership, active checks, tool allowlists, timeouts, and persisted `AgentExecution` records.
- **FR-5.6:** Step-by-step persistence (`workflow_executions`, `workflow_steps`) committed immediately after each step.
- **FR-5.7:** Server-enforced limits for nodes, edges, steps, duration, input bytes, state bytes, and recursion limit.
- **FR-5.8:** Frontend pages for workflow list, guided creation, detail/edit, execution run, and step-by-step trace inspection.

### Sprint 6 — RAG & Persistent Agent Memory
- **FR-6.1:** Reusable embedding provider abstraction (`OllamaEmbeddingProvider` using native `POST /api/embed`) with strict dimension/finiteness validation and configurable model settings.
- **FR-6.2:** Owner-scoped knowledge bases CRUD (`knowledge_bases`) and safe document ingestion (`knowledge_documents`, `document_chunks`) for PDF (text-based, no OCR), TXT, and Markdown with SHA-256 deduplication and deterministic overlapping chunking.
- **FR-6.3:** PostgreSQL `pgvector` cosine-similarity retrieval with explicit `501` refusal on non-PostgreSQL backends (never fabricates vector search).
- **FR-6.4:** Explicit agent-to-knowledge-base bindings (`agent_knowledge_bindings`) enforcing ownership and disabling unbound access across single-agent and LangGraph workflow executions.
- **FR-6.5:** Explicit persistent agent memories (`agent_memories`) scoped by owner and agent with CRUD, type/active filters, and zero automatic conversation saving.
- **FR-6.6:** Context injection into `AgentExecutionService` separating system prompt, curated memories, and delimited untrusted knowledge excerpts, with persisted source citations (`retrieval_metadata_json`).
- **FR-6.7:** Frontend UI for `/knowledge`, `/knowledge/[id]`, Agent Knowledge & Memory panels, Playground/History citations, and Workflow step source inspection.

### Sprint 7 — Visual Workflow Builder & Execution Visualization
- **FR-7.1:** React Flow (`@xyflow/react`) visual editor supporting `Start`, `Agent`, `Condition`, and `End` nodes with searchable drag-and-drop / click-to-add palette, minimap, zoom/pan, and directional edges.
- **FR-7.2:** Lossless bidirectional serialization mapping visual graphs strictly to existing Sprint 5 backend workflow schemas (visual `Condition` nodes compile into backend conditional `WorkflowEdge` rules).
- **FR-7.3:** Client-side pre-validation mirroring backend DAG invariants (cycles, self-loops, reachability, inactive agents, priorities, defaults, template syntax) with click-to-focus error items; backend remains final authority.
- **FR-7.4:** Bounded undo/redo history, dirty tracking, `beforeunload` warning, save/load roundtrips via existing HttpOnly BFF routes.
- **FR-7.5:** Visual execution trace mapping real persisted backend workflow steps onto graph nodes (`idle`, `running`, `succeeded`, `failed`) with node inspector showing outputs, errors, durations, tool calls, and Sprint 6 RAG sources.

### Sprint 8 — Durable Execution & Human-in-the-Loop
- **FR-8.1:** Asynchronous workflow enqueue (`POST /api/v1/workflows/{id}/run` → `202 Accepted`) with atomic execution + durable queue job persistence and `Idempotency-Key` support.
- **FR-8.2:** Database-backed durable queue (`workflow_execution_jobs`) with transactional PostgreSQL `FOR UPDATE SKIP LOCKED` claiming, worker leases, heartbeats, crash recovery, and bounded exponential retry backoff.
- **FR-8.3:** Independent background worker process (`python -m app.worker`) supporting concurrency limits, graceful shutdown, and checkpoint-based recovery.
- **FR-8.4:** Persistent LangGraph checkpointing (`AsyncSQLAlchemyCheckpointSaver` over `langgraph_checkpoints` / `langgraph_checkpoint_writes`) strictly isolated by execution `thread_id`.
- **FR-8.5:** First-class `approval` node using real LangGraph `interrupt()` / `Command(resume=...)` with owner-scoped, idempotent approve/reject decisions, expiration handling, and worker release while paused.
- **FR-8.6:** Cooperative cancellation across `queued`, `awaiting_approval`, and `running` (`cancel_requested`) executions.
- **FR-8.7:** Frontend `/approvals` inbox, `Approval` node in the visual editor, status polling, and cancel/review controls.

### Sprint 9 — PostgreSQL Production Hardening & Observability
- **FR-9.1:** Environment-driven PostgreSQL connection pooling (`pool_pre_ping`, sizing, recycle, checkout & connect timeouts) and runtime schema/`pgvector` checks.
- **FR-9.2:** Structured JSON/console logging with validated `X-Request-ID` correlation propagation across API requests and worker jobs, plus credential/prompt/response redaction.
- **FR-9.3:** Persisted bounded execution lifecycle events (`workflow_execution_events`) with retention cleanup and owner-scoped timeline queries.
- **FR-9.4:** Persistent worker heartbeats (`worker_heartbeats`) with stale worker detection.
- **FR-9.5:** Separated liveness (`/health`, `/api/v1/health`) and readiness (`/ready`, `/api/v1/ready`) endpoints where provider/worker outages degrade without marking the API unready.
- **FR-9.6:** Bounded-cardinality operational metrics (JSON + Prometheus exposition format) and fail-closed admin authorization (`users.is_admin` or `AGENTFLOW_ADMIN_EMAILS`).
- **FR-9.7:** Frontend `/operations` dashboard for readiness, owner-scoped execution analytics, events, failures, and admin-only global queue/worker telemetry.
- **FR-9.8:** Separately selectable `@pytest.mark.postgres` live PostgreSQL 19 integration suite (Sprint 9 verified `5/5` passed, `2c2e724`).

### Sprint 10 — Advanced Agent Evaluation & Benchmarking
- **FR-10.1:** Versioned owner-scoped evaluation datasets, benchmark cases, and reusable evaluation suites (`0009_add_evaluation_and_benchmarking`) with composite owner-scoped foreign keys.
- **FR-10.2:** Deeply immutable configuration and data snapshots (`config_hash`, `data_hash`) documenting exact reproducibility guarantees vs mutable external dependencies.
- **FR-10.3:** 12 allowlisted deterministic evaluators (`exact_match`, `contains`, `not_contains`, `json_valid`, `json_schema`, `tool_selection`, `tool_arguments`, `latency_budget`, `token_budget`, `workflow_status`, `workflow_reliability`, `rag_groundedness_ref`) without `eval`/`exec` or unsafe regex.
- **FR-10.4:** Optional prompt-injection-resistant `LLMJudgeEvaluator` via local Ollama with XML data delimiters, strict JSON Schema validation, bounded retries, separate token/latency telemetry, and `self_judged` warnings.
- **FR-10.5:** Completely isolated agent execution (`run_agent_isolated()`) producing zero rows in `agent_executions` or `agent_execution_tool_calls`, queued atomically in `evaluation_jobs` and processed by `WorkflowWorker`.
- **FR-10.6:** Regression comparison engine detecting compatibility mismatches, sample-size caveats (`< 20` cases), evaluator/case deltas, latency shifts, and overall verdicts (`improved`/`neutral`/`regressed`/`incompatible`).
- **FR-10.7:** Full `/evaluations` frontend UI (overview, datasets, cases, suites, new run, live-polling run detail, and comparison view) over 13 HttpOnly cookie BFF routes.
- **Intentional Deferrals:** Unbounded Python `regex_match` evaluator (ReDoS risk) and isolated workflow evaluation execution (`400 workflow_eval_unsupported`).

## 3. Sprint 11 — Production Readiness & Reliability
- **FR-11.1:** Strict judge output parsing (no silent coercion) and consistent `judge_max_tokens` (`64..4096`) bounds across schema, UI, and runtime.
- **FR-11.2:** Concurrency-safe expired-lease recovery (`FOR UPDATE SKIP LOCKED` on PostgreSQL) across both workflow and evaluation durable queues.
- **FR-11.3:** Consistent job/worker cancellation telemetry, enum-constrained `status` query filters, server-side self-comparison rejection, and per-case evaluator exception isolation.
- **FR-11.4:** Cross-process DB-backed `evaluation_db` summary in `/api/v1/operations/metrics`, explicit `metrics_scope: "process_local"` labeling, provider latency Prometheus gauge, and worker lease-recovery counter wiring.
- **FR-11.5:** Frontend retry-safe `Idempotency-Key` retention on network/`5xx` errors, explicit `Avg Pass Rate` scope labels, stable polling intervals, and deep-linked comparison loading.

## 4. Non-Functional & Security Requirements
- Strict owner scoping on every workflow, agent, and execution endpoint (uniform `404`).
- Zero `eval`/`exec`, dynamic imports, or arbitrary Python code in templates or routing rules.
- No hidden chain-of-thought exposure or sensitive prompt/token logging.
- All browser sessions use `HttpOnly` cookies (never `localStorage`/`sessionStorage`).
