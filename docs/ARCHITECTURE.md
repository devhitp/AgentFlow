# AgentFlow — System Architecture

## 1. High-Level Architecture (Sprint 5)

```text
┌──────────────────────────────┐   Same-origin JSON   ┌──────────────────────────────┐
│  Browser (Workflows & UI)    │ ───────────────────► │  Next.js App Router (BFF)    │
│  /workflows, /workflows/new  │ ◄─────────────────── │  /api/workflows/*            │
│  /workflows/[id]/run         │  HttpOnly Cookie     │  /api/workflow-executions/*  │
│  .../executions/[execId]     │                      │  (plus auth/agents/tools)    │
└──────────────────────────────┘                      └──────────────┬───────────────┘
                                                                     │ Bearer JWT
                                                                     ▼
                                                      ┌──────────────────────────────┐
                                                      │  FastAPI Backend             │
                                                      │  WorkflowDefinitionService   │
                                                      │  WorkflowExecutionService    │
                                                      │   ├── WorkflowValidationSvc  │
                                                      │   ├── LangGraph Compiler     │
                                                      │   ├── WorkflowNodeExecutor   │
                                                      │   └── AgentExecutionService  │
                                                      └──────┬───────────────┬───────┘
                                                             │ asyncpg       │ httpx
                                                             ▼               ▼
                                              ┌──────────────────┐   ┌──────────────────┐
                                              │  PostgreSQL      │   │  Ollama API      │
                                              │  0001..0004      │   │  /api/version    │
                                              │  workflows       │   │  /api/tags       │
                                              │  workflow_nodes  │   │  /api/chat       │
                                              │  workflow_edges  │   └──────────────────┘
                                              │  wf_executions   │
                                              │  workflow_steps  │
                                              └──────────────────┘
```

## 2. LangGraph Orchestration (`backend/app/workflows/`)

- `schemas.py`: Strict Pydantic models (`extra="forbid"`) for workflow nodes, edges, conditions, configs, runs, and responses.
- `state.py`: JSON-serializable `WorkflowState` `TypedDict` (no ORM objects, sessions, or HTTP clients).
- `routing.py`: Safe template parser/resolver (`{{input.message}}`, `{{steps.<node_key>.output}}`) and deterministic conditional routing DSL (`equals`, `not_equals`, `contains`, `not_empty`, explicit `is_default`). Zero `eval`/`exec`.
- `validation.py`: `WorkflowValidationService` checks node/edge limits, unique keys, single `start`, `end` presence, no self-loops, cycle detection (Kahn's topological sort), forward reachability from `start`, backward reachability to `end`, unambiguous routing/priorities, ancestor-only template references, and owned/active agents.
- `persistence.py`: `WorkflowPersistenceService` commits execution and step records immediately at each boundary.
- `executor.py`: `WorkflowNodeExecutor` resolves node prompts, enforces `max_agent_steps` and `max_state_bytes`, delegates directly to `AgentExecutionService.run_agent()`, links `agent_execution_id`, and persists step results immediately.
- `compiler.py`: `LangGraphWorkflowCompiler` builds a fresh `StateGraph(WorkflowState)` mapping `start` → `START`, `end` → `END`, agent nodes → async handlers, and edges → normal or conditional LangGraph edges.

## 3. Database Schema (Migration `0005_create_workflows_tables`)

- `workflows`: UUID PK, indexed `owner_id` FK (`users.id CASCADE`), `name`, `description`, `is_active`, timestamps.
- `workflow_nodes`: UUID PK, `workflow_id` FK (`CASCADE`), unique `(workflow_id, node_key)`, `node_type` (`start`/`agent`/`end`), nullable `agent_id` FK (`agents.id SET NULL`), `config` (`JSON`).
- `workflow_edges`: UUID PK, `workflow_id` FK (`CASCADE`), `source_node_key`, `target_node_key` (`<>` check), `condition` (`JSON`), `priority` (`>= 0`).
- `workflow_executions`: UUID PK, `workflow_id` FK (`CASCADE`), `owner_id` FK (`CASCADE`), `status` (`pending`/`running`/`succeeded`/`failed`/`cancelled`), `input_json`, `output_json`, `current_node_key`, `total_nodes`, `completed_nodes`, sanitized `error_code`/`error_message`, `duration_ms`, timestamps, composite index `ix_wf_executions_owner_wf_created`.
- `workflow_steps`: UUID PK, `workflow_execution_id` FK (`CASCADE`), `node_key`, `agent_id` FK (`SET NULL`), `agent_execution_id` FK (`agent_executions.id SET NULL`), `sequence_number` (`>= 1`), `status` (`running`/`succeeded`/`failed`), `input_json`, `output_json`, `duration_ms`, sanitized errors, timestamps, composite index `ix_workflow_steps_exec_seq`.

## 4. Workflow Safety Limits

| Env Variable | Default | Purpose |
| --- | --- | --- |
| `AGENTFLOW_WORKFLOW_MAX_NODES` | `20` | Max nodes in a workflow definition |
| `AGENTFLOW_WORKFLOW_MAX_EDGES` | `40` | Max edges in a workflow definition |
| `AGENTFLOW_WORKFLOW_MAX_AGENT_STEPS` | `20` | Max executed agent steps per run |
| `AGENTFLOW_WORKFLOW_MAX_DURATION_SECONDS` | `300` | Wall-clock timeout per workflow run |
| `AGENTFLOW_WORKFLOW_MAX_INPUT_BYTES` | `16384` | Max workflow input message size |
| `AGENTFLOW_WORKFLOW_MAX_STATE_BYTES` | `65536` | Max accumulated workflow state/output bytes |
| `AGENTFLOW_WORKFLOW_RECURSION_LIMIT` | `40` | LangGraph `recursion_limit` passed to `ainvoke` |

## 5. API Endpoints

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST/GET` | `/api/v1/workflows` | Bearer | Create / paginated list of owned workflows |
| `GET/PATCH/DELETE` | `/api/v1/workflows/{workflow_id}` | Bearer | Read / update / delete owned workflow |
| `POST` | `/api/v1/workflows/{workflow_id}/run` | Bearer | Compile & invoke LangGraph DAG |
| `GET` | `/api/v1/workflows/{workflow_id}/executions` | Bearer | Paginated execution history |
| `GET` | `/api/v1/workflow-executions/{execution_id}` | Bearer | Execution detail with steps |
| `GET` | `/api/v1/workflow-executions/{execution_id}/steps` | Bearer | Ordered step list |

## 6. Checkpointing & Recovery Limitations
- Each run executes a fresh compiled `StateGraph` with JSON-serializable state and persists every completed step immediately to SQLAlchemy.
- Durable process-crash resume via a persistent PostgreSQL LangGraph checkpointer is **not** implemented yet and is planned for a future sprint.

## 7. RAG & Persistent Agent Memory (Sprint 6)

### Modules
- `backend/app/embeddings/`: `EmbeddingProvider` Protocol (`check_health`, `get_model_info`, `list_models`, `embed_texts`, `embed_query`, `close`), `validate_vectors()` enforcing count/dimensions/finiteness, and `OllamaEmbeddingProvider` using native `POST /api/embed` (`follow_redirects=False`, reusable `httpx.AsyncClient`).
- `backend/app/knowledge/`:
  - `extraction.py`: Safe in-memory extraction for `.pdf` (`pypdf`, no OCR), `.txt`, and `.md`/`.markdown`, path traversal sanitization, UTF-8 validation, size caps, SHA-256 checksums.
  - `chunking.py`: Deterministic overlapping character chunker (defaults `3200` chars ≈ 800 tokens, `480` chars ≈ 120 tokens overlap, paragraph/sentence/word boundary alignment, PDF `page_number` preservation).
  - `ingestion.py`: `DocumentIngestionPipeline` (`pending` → `processing` → `completed` / `failed`), batch embedding, duplicate checksum `409`, partial chunk cleanup on error.
  - `retrieval.py`: `VectorRetrievalRepository` Protocol and `PgVectorRetrievalRepository` using `cosine_distance` on PostgreSQL; returns `501 vector_search_requires_postgresql` on non-PostgreSQL dialects.
  - `ranking.py`: `RetrievedChunk`, `cosine_similarity`, and `format_knowledge_context()` delimiting retrieved chunks as `UNTRUSTED REFERENCE DATA`.
- `backend/app/memory/`: `schemas.py` and `retrieval.py` (`format_memory_context()` kept distinct from system prompt and knowledge excerpts).
- `backend/app/services/knowledge_service.py` & `memory_service.py`: Owner-scoped CRUD, bindings, and optional embedding persistence (memory CRUD succeeds with `embedding_model=None` when no embedding model is installed).

### Database Schema (Migration `0006_add_rag_and_memory`)
- Enables `CREATE EXTENSION IF NOT EXISTS vector` on PostgreSQL.
- `knowledge_bases`: UUID PK, `owner_id` FK (`CASCADE`), `name`, `description`, timestamps.
- `knowledge_documents`: UUID PK, `knowledge_base_id` FK (`CASCADE`), `owner_id` FK (`CASCADE`), `display_filename`, `mime_type`, `file_size_bytes`, unique `(knowledge_base_id, checksum_sha256)`, `status`, `metadata_json`, `chunk_count`, `embedding_model`, `embedding_dimensions`, sanitized errors, timestamps.
- `document_chunks`: UUID PK, `document_id`, `knowledge_base_id`, `owner_id`, `chunk_index`, `content`, `metadata_json`, `embedding` (`VECTOR(768)` on PostgreSQL, `JSON` variant for SQLite schema compatibility), `embedding_model`, `embedding_dimensions`, HNSW cosine index `ix_document_chunks_embedding_hnsw` on PostgreSQL.
- `agent_knowledge_bindings`: UUID PK, unique `(agent_id, knowledge_base_id)`, `enabled`, timestamps.
- `agent_memories`: UUID PK, `owner_id`, `agent_id`, `memory_type` (`preference`/`project_context`/`instruction`/`fact`/`other`), `content`, `metadata_json`, optional `embedding`, `embedding_model`, `is_active`, timestamps.
- `agent_executions.retrieval_metadata_json`: JSON storing searched KB IDs, retrieved chunk/document IDs, embedding model, retrieval duration, memory IDs/count, and source excerpts (never raw vectors).

### RAG & Memory API Endpoints

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/providers/embeddings/status` | Bearer | Embedding provider connectivity & model availability |
| `GET` | `/api/v1/providers/embeddings/models` | Bearer | Installed models on embedding provider |
| `POST/GET` | `/api/v1/knowledge-bases` | Bearer | Create / list owned knowledge bases |
| `GET/PATCH/DELETE` | `/api/v1/knowledge-bases/{kb_id}` | Bearer | Read / update / delete owned knowledge base |
| `POST/GET` | `/api/v1/knowledge-bases/{kb_id}/documents` | Bearer | Upload (multipart) / list documents |
| `GET/DELETE` | `/api/v1/documents/{document_id}` | Bearer | Read / delete owned document |
| `POST` | `/api/v1/knowledge-bases/{kb_id}/search` | Bearer | Semantic cosine search (`501` on SQLite) |
| `GET/PUT` | `/api/v1/agents/{agent_id}/knowledge` | Bearer | List / update agent knowledge bindings |
| `POST/GET` | `/api/v1/agents/{agent_id}/memories` | Bearer | Explicitly create / list agent memories |
| `GET/PATCH/DELETE` | `/api/v1/agents/{agent_id}/memories/{memory_id}` | Bearer | Read / update / delete owned memory |

## 8. Visual Workflow Builder & Execution Visualization (Sprint 7)

### Pure Mapping & Logic Layer (`frontend/src/lib/workflows/`)
- `types.ts`: Editor node/edge data types, visual execution states (`idle`, `running`, `succeeded`, `failed`), validation issues, and snapshot contracts.
- `mapper.ts`: Explicit bidirectional mapping between backend `Workflow` definitions and React Flow graphs (`workflowToFlow` with Kahn topological layered layout; `flowToWorkflow` compiling visual `Condition` nodes directly into backend conditional `WorkflowEdge`s and omitting UI-only `config`/labels from `start`/`end` nodes so backend `extra="forbid"` validation passes cleanly).
- `validation.ts`: Client-side DAG pre-validator mirroring `WorkflowValidationService` (node/edge limits, single `start`, `end` reachability, cycles, self-loops, active owned agents, conditional priorities/defaults, safe template syntax and ancestor references). Backend validation remains authoritative.
- `history.ts`: Bounded immutable undo/redo stack (`MAX_HISTORY_ENTRIES = 50`).
- `execution.ts`: Maps persisted `WorkflowExecution`/`WorkflowStep` records onto node states and provides `pollExecutionStatus()` with exponential backoff on transient errors, `AbortSignal` cleanup, and immediate stop on terminal status (`succeeded`, `failed`, `cancelled`).

### Client Components (`frontend/src/components/workflows/`)
- `workflow-editor.tsx` & `workflow-canvas.tsx`: React Flow canvas with custom `start-node.tsx`, `agent-node.tsx`, `condition-node.tsx`, `end-node.tsx`, shared status frame `workflow-node.tsx`, and `workflow-minimap.tsx`.
- `node-palette.tsx`, `node-config-panel.tsx` (handles both node settings and direct edge routing conditions), `workflow-toolbar.tsx`, `workflow-validation-panel.tsx` (click-to-focus issues), and `execution-node-details.tsx` (lazy-fetches linked `agent_execution_id` for Sprint 4 tool call summaries and Sprint 6 RAG source citations).

### Routes & Existing BFF Reuse
- `/workflows/new` — Visual Builder / classic Form toggle.
- `/workflows/[id]/edit` — Full-width visual editor for saved workflows.
- `/workflows/[id]/executions/[executionId]` — Visual Trace (read-only graph) / Step List toggle.
- Reuses all existing Sprint 5/6 `HttpOnly` cookie BFF routes (`/api/workflows/*`, `/api/workflow-executions/*`, `/api/agents`, `/api/executions/[id]`). No JWTs are stored in browser storage.

### Current Execution Limitations
- Cooperative cancellation checks happen at safe node boundaries; an already-in-flight external HTTP call to Ollama cannot always be forcibly interrupted mid-token.
- SQLite is supported for local development and deterministic tests, not for multi-host production `FOR UPDATE SKIP LOCKED` locking guarantees.

## 9. Durable Execution, Checkpointing & Human Approvals (Sprint 8)

### Execution Lifecycle
`API POST /workflows/{id}/run` → Validate DAG & active owned agents → Atomically persist `workflow_executions` (`status="queued"`) + `workflow_execution_jobs` (`job_type="start"`) → Return `202 Accepted` → Background `WorkflowWorker` claims job with lease → Runs compiled LangGraph `StateGraph` with persistent checkpointer →
- On completion: marks execution `succeeded` and job `completed`.
- On `approval` node `interrupt()`: saves LangGraph checkpoint, persists `workflow_execution_approvals` (`pending`), marks execution `awaiting_approval`, completes queue job (releasing worker slot).
- On owner `POST /approvals/{id}/approve`: atomically marks approval `approved`, sets execution `queued`, enqueues `job_type="resume"` with `Command(resume=...)` payload.
- On owner `POST /approvals/{id}/reject`: atomically marks approval `rejected`, cancels queued jobs, marks step & execution `failed` (`approval_rejected`).
- On transient failure / expired lease: re-queues with bounded exponential backoff up to `max_attempts`; resumes from latest saved checkpoint so already-completed nodes are not re-executed.

### Three Distinct Persistence Layers
1. **Durable Job Queue (`workflow_execution_jobs`)**: Tracks scheduling, worker leases, heartbeats, attempts, and crash recovery.
2. **LangGraph Checkpoints (`langgraph_checkpoints`, `langgraph_checkpoint_writes`)**: Custom `AsyncSQLAlchemyCheckpointSaver(BaseCheckpointSaver)` storing serialized graph state via LangGraph's `JsonPlusSerializer` using our existing async SQLAlchemy engine (`asyncpg` / `aiosqlite`) — avoiding a separate `psycopg` pool. Strictly scoped by `thread_id = str(execution.id)`.
3. **Application Observability (`workflow_executions`, `workflow_steps`, `workflow_execution_approvals`)**: Stores user-facing statuses, inputs/outputs, durations, errors, and human decisions.

### Sprint 8 API Endpoints

| Method | Path | Status | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/workflows/{workflow_id}/run` | `202` | Validate & enqueue durable execution (`Idempotency-Key` supported) |
| `POST` | `/api/v1/workflow-executions/{execution_id}/cancel` | `200` | Cooperative cancellation (`queued`/`awaiting_approval`/`running`) |
| `GET` | `/api/v1/approvals` | `200` | Paginated owner-scoped approvals (`?status=pending`) |
| `GET` | `/api/v1/approvals/{approval_id}` | `200` | Single owned approval (`404` cross-user) |
| `POST` | `/api/v1/approvals/{approval_id}/approve` | `200` | Idempotent approve + atomic resume job enqueue |
| `POST` | `/api/v1/approvals/{approval_id}/reject` | `200` | Idempotent reject + terminate workflow execution |

## 10. PostgreSQL Hardening & Observability (Sprint 9)

### Database Pool & Health (`backend/app/db/session.py`)
- Single `DatabaseManager` per API/worker process with `pool_pre_ping=True`.
- PostgreSQL-specific `pool_size`, `max_overflow`, `pool_timeout`, `pool_recycle`, and `asyncpg` `connect_args={"timeout": ...}`.
- Runtime checks: `ping()`, `check_schema()` (validating `REQUIRED_TABLES`), `check_pgvector()` (`pg_extension` check), and sanitized `pool_status()`.

### Structured Logging, Correlation & Metrics
- `backend/app/core/logging.py`: `ContextVar` correlation IDs (`request_id`, `execution_id`, `workflow_id`, `job_id`, `worker_id`, `agent_id`, `user_id`), `JsonLogFormatter` (auto-selected in `production`), `ConsoleLogFormatter`, credential/URL/prompt redaction, and idempotent handler setup.
- `backend/app/core/middleware.py`: `RequestContextMiddleware` validates incoming `X-Request-ID` (`^[a-zA-Z0-9_-]{8,128}$`) or generates a UUID hex, echoes it on every response, records API latency/status metrics, and suppresses noisy 2xx health/readiness logs.
- `backend/app/core/metrics.py`: Thread-safe `MetricsRegistry` with strictly bounded labels (HTTP method, status class, provider name — never user/workflow/execution IDs).

### Observability Schema (Migration `0008_add_observability_tables`)
- `users.is_admin` (`Boolean`, default `false`).
- `workflow_execution_events`: UUID PK, `execution_id`, `workflow_id`, `owner_id`, nullable `job_id`, checked `event_type` (16 lifecycle events), `correlation_id`, bounded/sanitized `metadata_json` (max 2048 bytes), `created_at`, composite indexes for execution/owner/type queries.
- `worker_heartbeats`: `worker_id` PK, `status` (`starting`/`idle`/`busy`/`draining`/`stopped`), `current_job_id`, `current_execution_id`, `processed_jobs`, `failed_jobs`, `concurrency`, `started_at`, `last_heartbeat_at`, `stopped_at`.

### Authorization Model & Sprint 9 Endpoints
- Global telemetry requires `CurrentAdminUser` (fail-closed: `user.is_admin == True` OR `user.email.lower()` in `AGENTFLOW_ADMIN_EMAILS`). Default empty allowlist denies global access with `403`.
- Cross-user execution event reads return uniform `404`.

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health`, `/api/v1/health` | Public | Fast process liveness check |
| `GET` | `/ready`, `/api/v1/ready` | Public | DB/schema/pgvector/worker/Ollama readiness (`503` if DB/schema down; provider/worker degrade only) |
| `GET` | `/api/v1/workflow-executions/{id}/events` | Bearer (owner) | Paginated ordered lifecycle events (`404` cross-user) |
| `GET` | `/api/v1/operations/overview` | Bearer | Owner-scoped analytics, queue, events, failures (+ global queue/workers if admin) |
| `GET` | `/api/v1/operations/queue` | Admin (`403`) | Global queue summary |
| `GET` | `/api/v1/operations/workers` | Admin (`403`) | Worker heartbeats with stale detection |
| `GET` | `/api/v1/operations/events` | Bearer / Admin | Owner events by default; `?scope=global` requires admin |
| `GET` | `/api/v1/operations/metrics` | Admin (`403`) | JSON snapshot or `?format=prometheus` text |

### Verification Boundary
- Unit/API tests and offline PostgreSQL DDL cover `0001`–`0009`.
- Sprint 9 live PostgreSQL 19 verification passed `5/5` (`2c2e724`). Sprint 10 adds 3 additional `@pytest.mark.postgres` tests (`8` total) covering migration `0009` composite FKs, concurrent `evaluation_jobs` claiming, and concurrent expired-lease recovery.

## 11. Agent Evaluation & Benchmarking (Sprint 10)

### Schema (Migration `0009_add_evaluation_and_benchmarking`)
- `evaluation_datasets`, `evaluation_cases`, `evaluation_suites`, `evaluation_runs`, `evaluation_case_results`, and `evaluation_jobs`.
- Enforces composite owner-scoped foreign keys at the database layer so cross-owner dataset, suite, run, and case links are rejected by PostgreSQL itself.
- Uses PostgreSQL 15+ column-list `ON DELETE SET NULL (<col>)` to preserve historical run records when deleting datasets/suites/cases. Because SQLite lacks column-list `SET NULL`, `EvaluationDatasetService` and `EvaluationSuiteService` explicitly detach nullable historical foreign keys prior to deletion.
- Includes a data-safe downgrade preflight (guarded against `--sql` offline DDL mode).

### Reproducibility & Immutable Snapshots (`backend/app/evaluations/snapshot.py`)
- Separates **configuration snapshot** (`config_hash`: agent parameters, tool schemas/versions, suite evaluators, thresholds, judge config, KB/memory refs) from **data snapshot** (`data_hash`: frozen test cases and expected outputs).
- Deeply immutable via `MappingProxyType` / `tuple` containers and canonical UTC-normalized JSON SHA-256 (`allow_nan=False`).
- Explicitly records `reproducibility_level` (`config_and_data_frozen` vs `reference_backed_mutable`), mutable dependencies (Ollama model weights, external KB document chunks, memory content), and limitations.

### Execution Isolation, Evaluators & Queue
- **Isolated execution:** `AgentExecutionService.run_agent_isolated()` executes the exact same bounded tool/RAG/memory loop as `run_agent()` while persisting **zero rows** to `agent_executions` or `agent_execution_tool_calls`.
- **Workflow evaluation guard:** `target_type="workflow"` requests are explicitly rejected with `400 workflow_eval_unsupported` until an isolated workflow execution path exists without polluting `workflow_executions` or auto-approving interrupts.
- **Deterministic evaluators:** 12 pure, bounded allowlisted evaluators in `backend/app/evaluations/evaluators/deterministic.py` (no `eval`/`exec`, pure-Python JSON Schema subset). Unbounded Python `regex_match` is intentionally deferred (ReDoS risk).
- **LLM-as-a-Judge:** `LLMJudgeEvaluator` wraps untrusted fields in XML delimiters with closing-tag breakout escaping, requests strict JSON Schema output (`response_format`), uses `temperature=0.0`, caps retries at `1` (`0` on missing model), emits separate judge token/latency telemetry, never fabricates pass scores, and flags `self_judged=True` when the judge model matches the target agent model.
- **Durable queue & worker:** `EvaluationJobQueue` isolates evaluation jobs from `workflow_execution_jobs`, using PostgreSQL `FOR UPDATE SKIP LOCKED` (atomic conditional claim fallback on SQLite), worker leases, heartbeats, and bounded exponential backoff. `WorkflowWorker` polls both queues.
- **Metrics:** Bounded-cardinality counters/histograms (`observe_eval_run`, `observe_eval_case`, `inc_eval_judge_error`, `agentflow_provider_latency_ms_avg`) wired through `WorkflowWorker` and exposed via JSON and Prometheus formats. In-memory counters carry `"metrics_scope": "process_local"` because separate API and worker processes maintain independent counters; `/api/v1/operations/metrics` also includes cross-process DB-backed `evaluation_db` counts.
- **Reliability & Recovery:** Both `WorkflowJobQueue.recover_expired_leases()` and `EvaluationJobQueue.recover_expired_leases()` use PostgreSQL `FOR UPDATE SKIP LOCKED` and conditional SQLite `UPDATE`s. Per-case evaluator exceptions isolate to `evaluator_runtime_error` without aborting the batch.

### Server-Enforced Limits (`backend/app/core/config.py`)
| Setting | Default | Bound |
| --- | --- | --- |
| `AGENTFLOW_EVAL_MAX_CASES_PER_RUN` | `100` | `1..100` |
| `AGENTFLOW_EVAL_CASE_CONCURRENCY` | `1` | `1..8` |
| `AGENTFLOW_EVAL_CASE_TIMEOUT_SECONDS` | `120.0` | `1.0..600.0` |
| `AGENTFLOW_EVAL_RUN_TIMEOUT_SECONDS` | `1800.0` | `10.0..7200.0` (`>= case_timeout`) |
| `AGENTFLOW_EVAL_JUDGE_MAX_RETRIES` | `1` | `0..1` |
| `AGENTFLOW_EVAL_MAX_INPUT_BYTES` | `16384` | `256..65536` |
| `AGENTFLOW_EVAL_MAX_OUTPUT_BYTES` | `32768` | `256..262144` |

### Sprint 10 API Endpoints & Frontend BFF
- Backend: `/api/v1/evaluations/{evaluators,datasets,datasets/{id}/cases,suites,runs,runs/{id}/results,runs/{id}/cancel,runs/{id}/job,compare}` (strict `extra="forbid"`, recursive forbidden-key checks, merged-state validation on `PATCH /suites/{id}`).
- Frontend: 13 matching HttpOnly cookie BFF handlers under `/api/evaluations/**` and 7 App Router pages under `/evaluations/**` (`overview`, `datasets`, `datasets/[id]`, `suites`, `runs/new`, `runs/[id]`, `compare`).
