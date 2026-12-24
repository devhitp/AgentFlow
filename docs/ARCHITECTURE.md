# AgentFlow — System Architecture

## 1. High-Level Architecture (Sprint 0)

Sprint 0 establishes a clean, decoupled two-service monorepo:

```text
┌─────────────────────────────┐         HTTP / JSON         ┌─────────────────────────────┐
│   AgentFlow Frontend        │  ───────────────────────►   │   AgentFlow Backend         │
│   Next.js (App Router)      │     (planned integration)   │   FastAPI + Pydantic        │
│   TypeScript + Tailwind     │  ◄───────────────────────   │   Uvicorn                   │
│   shadcn/ui + Lucide Icons  │                             │   GET /health               │
└─────────────────────────────┘                             └─────────────────────────────┘
```

Each service is independently installable, testable, and deployable.

## 2. Frontend Responsibilities (`frontend/`)

- **Application Shell:** Provides the persistent sidebar navigation, responsive mobile drawer, and top bar chrome.
- **Routing & Composition:** Uses Next.js App Router (`src/app/`) with Server Components by default and small, focused Client Components only where browser interactivity is required (e.g., mobile navigation drawer).
- **UI System:** Built on Tailwind CSS and shadcn/ui primitives under `src/components/ui/` for accessible, consistent, neutral developer-tool styling.
- **Feature Components:** Organized by area (`components/layout/`, `components/dashboard/`) with shared TypeScript contracts in `src/types/`.
- **Configuration:** Public runtime values are isolated in `src/lib/config.ts` and sourced from `NEXT_PUBLIC_*` environment variables.
- **State Discipline:** No fabricated metrics or mocked backend functionality; placeholders communicate Sprint 0 status clearly.

## 3. Backend Responsibilities (`backend/`)

The FastAPI backend uses an application-factory pattern (`create_app()` in `app/main.py`) with strict separation of concerns:

| Module | Responsibility |
| --- | --- |
| `app/main.py` | Instantiates FastAPI, manages startup/shutdown `lifespan`, registers CORS, exception handlers, and routers. |
| `app/core/config.py` | Typed `Settings` via `pydantic-settings`, loading `AGENTFLOW_*` variables from environment/`.env`. |
| `app/core/logging.py` | Configures consistent structured console logging driven by `AGENTFLOW_LOG_LEVEL`. |
| `app/core/errors.py` | Defines `AppError` and global handlers for domain, HTTP, validation, and unexpected errors returning a uniform `{ "error": { "code", "message", "details?" } }` envelope. |
| `app/schemas/` | Pure Pydantic request/response contracts decoupled from HTTP routing and internal logic. |
| `app/services/` | Domain and operational logic (e.g., `get_health_status`) testable independently of FastAPI. |
| `app/api/routes/` | Thin HTTP route handlers that delegate work to services and declare OpenAPI metadata. |
| `app/api/router.py` | Central router registry (ready to mount `/api/v1/*` domain routers in later sprints). |
| `tests/` | Isolated Pytest suite using `create_app(settings=...)` and FastAPI `TestClient`. |

### Error Handling Strategy

- Domain errors raise `AppError(message, code=..., status_code=...)`.
- Starlette HTTP errors and Pydantic validation errors are normalized into the same JSON envelope.
- Unexpected exceptions are logged with full stack trace server-side while returning a sanitized `500` payload to clients so internal details are never leaked.

## 4. Future Orchestration Architecture (Planned)

Future sprints will extend this foundation without collapsing service boundaries:

```text
                                ┌──────────────────────────────────┐
                                │        AgentFlow Frontend        │
                                │  Dashboard · Builder · Traces    │
                                └────────────────┬─────────────────┘
                                                 │ REST + SSE/WebSocket
                                ┌────────────────▼─────────────────┐
                                │        FastAPI Control Plane     │
                                │  Auth · Registry · Run Gateway   │
                                └──────┬──────────────────┬────────┘
                                       │                  │
                      Persist / Query  │                  │ Enqueue Jobs
                                       ▼                  ▼
                    ┌──────────────────────┐    ┌──────────────────────┐
                    │  PostgreSQL+pgvector │    │   Redis (Broker /    │
                    │  Agents, Workflows,  │    │   State / PubSub)    │
                    │  Runs, Traces, Vecs  │    └──────────┬───────────┘
                    └──────────────────────┘               │
                                                           ▼
                                                ┌──────────────────────┐
                                                │    Celery Workers    │
                                                │   LangGraph Engine   │
                                                │  Tools & Checkpoints │
                                                └──────────┬───────────┘
                                                           │
                                                           ▼
                                                ┌──────────────────────┐
                                                │   Ollama (Local LLM) │
                                                │   & Optional APIs    │
                                                └──────────────────────┘
```

### Key Architectural Decisions for Future Sprints

1. **Control Plane vs. Execution Plane:** FastAPI handles validation, metadata, and job dispatch; Celery workers run potentially slow multi-step LangGraph executions asynchronously.
2. **State Persistence & Vector Memory:** PostgreSQL stores relational records (agents, workflows, runs, evaluations), while `pgvector` keeps embeddings alongside transactional data to avoid early operational sprawl.
3. **Local-First Inference:** Ollama provides reproducible, zero-cost local model execution behind an adapter interface so alternative providers can be added later without changing orchestration logic.
4. **Traceability:** Each workflow run produces a unique run ID and structured step events persisted in PostgreSQL and streamed back via Redis Pub/Sub and SSE/WebSockets.
5. **Reproducible Environments:** Docker Compose will orchestrate frontend, backend, worker, PostgreSQL/pgvector, Redis, and optional Ollama profiles once those components exist.

## 5. Data Flow

### Current (Sprint 0)
1. Client sends `GET /health` to the FastAPI backend.
2. `read_health` retrieves `Settings` from `app.state.settings`.
3. `services.health.get_health_status(settings)` builds a `HealthResponse` with status `"ok"`, service metadata, active environment, and UTC ISO-8601 timestamp.
4. FastAPI validates and serializes the response as JSON.

### Target (Multi-Agent Execution)
1. User triggers a workflow run from the Next.js UI.
2. FastAPI validates input, creates a `pending` run record in PostgreSQL, and dispatches a job to Redis/Celery.
3. A Celery worker hydrates the LangGraph definition, retrieves memory context via `pgvector`, invokes models via Ollama, executes approved tools, and records step traces.
4. Incremental progress events publish over Redis and stream to the frontend dashboard in real time.
5. Upon completion or failure, final outputs, metrics, and evaluation hooks are persisted for inspection and regression testing.
