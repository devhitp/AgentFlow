# AgentFlow — System Architecture

## Overview

AgentFlow is a local-first AI agent management and orchestration platform. The system consists of a Next.js frontend (with BFF proxy), a FastAPI backend, a LangGraph orchestration engine, PostgreSQL with pgvector, a background worker, and Ollama for local LLM inference.

## System Architecture Diagram

```mermaid
graph TB
    subgraph "Browser"
        UI[Next.js 16 App Router<br/>React, Tailwind, shadcn/ui]
    end

    subgraph "Frontend (Node.js)"
        BFF[BFF Route Handlers<br/>/api/** proxy]
        Cookie[HttpOnly Session Cookie<br/>agentflow_session]
    end

    subgraph "Backend (Python)"
        API[FastAPI Application<br/>Uvicorn]
        Auth[Auth Service<br/>Argon2id + JWT]
        RateLimit[Fixed-Window Rate Limiter<br/>In-Memory, 10K keys]
        AgentSvc[Agent Execution Service<br/>Ollama provider]
        WF[Workflow Engine<br/>LangGraph compiler]
        RAG[RAG & Knowledge Service<br/>pgvector + hybrid search]
        Eval[Evaluation Service<br/>12 evaluators + LLM judge]
        Org[Organization Service<br/>RBAC, quotas, audit]
        Worker[Background Worker<br/>python -m app.worker]
    end

    subgraph "Data Layer"
        PG[(PostgreSQL 17<br/>+ pgvector)]
        Checkpoints[LangGraph Checkpoints<br/>AsyncSQLAlchemyCheckpointSaver]
    end

    subgraph "Local LLM"
        Ollama[Ollama HTTP API<br/>127.0.0.1:11434]
        Models[phi3:mini<br/>nomic-embed-text<br/>moondream]
    end

    UI -->|Same-origin requests| BFF
    BFF -->|Bearer JWT from cookie| API
    BFF --- Cookie
    API --> Auth
    API --> RateLimit
    API --> AgentSvc
    API --> WF
    API --> RAG
    API --> Eval
    API --> Org
    WF --> Checkpoints
    Checkpoints --> PG
    AgentSvc -->|httpx| Ollama
    RAG -->|httpx| Ollama
    Eval -->|httpx| Ollama
    Ollama --> Models
    API -->|asyncpg| PG
    Worker -->|asyncpg| PG
    Worker -->|httpx| Ollama
```

## Component Descriptions

### Frontend (Next.js 16 App Router)
- Server components and client components with TypeScript
- BFF route handlers under `/api/**` proxy to backend using Bearer JWT from HttpOnly session cookie
- Visual workflow builder using React Flow (`@xyflow/react`)
- Tailwind CSS 4 + shadcn/ui component library

### Backend (FastAPI)
- Async SQLAlchemy 2.x with asyncpg driver
- Pydantic models with `extra="forbid"`
- JWT HS256 with jti/iss/exp/iat/sub/type/aud claims
- Argon2id password hashing
- Fail-closed production configuration validation
- Structured JSON logging with X-Request-ID correlation

### LangGraph Orchestration
- StateGraph compilation from workflow definitions
- Conditional routing DSL (equals, not_equals, contains, not_empty, is_default)
- Safe template parser (`{{input.message}}`, `{{steps.<node_key>.output}}`)
- No eval/exec — deterministic template parser only
- Bounded recursion, node/edge limits, agent-step caps, byte caps

### Background Worker
- `python -m app.worker` — durable workflow and evaluation queues
- Lease recovery with `FOR UPDATE SKIP LOCKED`
- Cooperative cancellation support
- Independent process from API server

### PostgreSQL + pgvector
- 31 tables across migrations 0001–0012
- pgvector for semantic search in RAG pipeline
- Composite owner-scoped foreign keys
- Append-only audit log trigger
- `FOR UPDATE SKIP LOCKED` for job queue claims

### Ollama (Local LLM)
- Native HTTP API at `http://127.0.0.1:11434`
- Never auto-downloads models
- Models: phi3:mini (LLM), nomic-embed-text (embeddings), moondream (vision, optional)

## Data Flow Summary

1. User interacts with Next.js frontend
2. Frontend BFF proxies to FastAPI backend with Bearer JWT
3. Backend authenticates via JWT, enforces RBAC and tenant isolation
4. Agent/workflow execution delegates to LangGraph orchestration
5. LangGraph calls Ollama for model inference
6. RAG pipeline queries pgvector for semantic retrieval
7. Results persisted to PostgreSQL
8. Background worker handles durable queues and evaluation jobs
9. Frontend displays results via same-origin JSON responses

## Deployment Topology

- **Local-first**: Single machine, Docker Compose for PostgreSQL
- **API/Worker**: Run natively via uvicorn/python (not containerized in default compose)
- **Frontend**: Next.js dev server or production build
- **Public access**: Cloudflare Quick Tunnel (temporary, not permanent)
- **Database**: Docker PostgreSQL (pgvector/pgvector:pg17) on port 5432
```<|end|><|start|>Write to=assistant<|channel|>analysis <|constrain|>xml<|message|><rfl:parameter name="file_path">
D:/Coding/AgentFlow/docs/architecture/agent-execution-flow.md