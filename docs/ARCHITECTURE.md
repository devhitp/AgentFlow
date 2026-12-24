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
- Durable process-crash resume via a persistent PostgreSQL LangGraph checkpointer is **not** implemented in Sprint 5 and is planned for a future sprint.
