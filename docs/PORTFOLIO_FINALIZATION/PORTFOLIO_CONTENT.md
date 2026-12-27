# Portfolio Content — CodeWithHitesh

**Brand:** CodeWithHitesh
**Website:** codewithhitesh.dev (planned)
**GitHub:** https://github.com/devhitp
**LinkedIn:** https://www.linkedin.com/in/hitesh-pareek-5148a8394/
**Brand phrase:** code. create. iterate.

---

## A. Hero Section

**Headline:** Building Software and AI-Powered Systems

**Description:** I'm a B.Tech Computer Science student who builds practical software and AI engineering projects — from local-first AI agent orchestration platforms to privacy-first desktop applications. I learn by implementing, testing, and shipping real systems.

**Primary CTA:** Explore Projects
**Secondary CTA:** Contact Me

---

## B. About Me

I'm a B.Tech Computer Science and Engineering student at Parul University with a strong interest in AI engineering, software development, and cloud technologies. I learn through building real projects — implementing systems end to end, writing tests, and documenting engineering decisions. My focus areas include AI agents and orchestration, retrieval-augmented generation (RAG), local AI inference, full-stack development, and developer tooling.

---

## C. Technical Skills

### Programming Languages
- Python (practical experience — backend, AI, scripting)
- TypeScript (practical experience — frontend, BFF)
- JavaScript (practical experience — frontend)

### Frontend
- Next.js 16 (App Router)
- React, Tailwind CSS 4, shadcn/ui
- React Flow (visual workflow builder)

### Backend
- FastAPI, Pydantic, Uvicorn
- SQLAlchemy 2.x (async), Alembic
- LangGraph 1.3 (agent orchestration)

### AI/ML
- Ollama (local LLM inference)
- RAG (retrieval-augmented generation)
- pgvector (semantic search)
- Hybrid retrieval (RRF fusion)
- Prompt engineering and injection defenses

### Databases
- PostgreSQL 17 + pgvector
- SQLAlchemy async ORM
- Alembic migrations

### Cloud & DevOps
- Docker, Docker Compose
- GitHub Actions CI
- Cloudflare Quick Tunnel (temporary demos)

### Tools and Technologies
- Git, GitHub
- Pytest, Ruff, ESLint, TypeScript
- VS Code

---

## D. Featured Projects

### AgentFlow — AI Agent Management & Orchestration Platform

**Repository:** https://github.com/devhitp/AgentFlow

**Problem:** Building AI agents is straightforward; managing them in production requires orchestration, RAG, evaluation, governance, and observability — all of which are typically scattered across separate tools.

**What it does:** AgentFlow provides a unified platform for creating, configuring, executing, monitoring, governing, and evaluating AI agents and multi-agent workflows — all running locally.

**Technical architecture:**
- **Frontend:** Next.js 16 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui, React Flow
- **Backend:** Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2.x async, Alembic, LangGraph 1.3
- **Database:** PostgreSQL 17 + pgvector (31 tables, 12 migrations)
- **Local LLM:** Ollama (phi3:mini, nomic-embed-text, moondream)
- **Deployment:** Docker Compose (4 services: postgres, api, worker, frontend), Cloudflare Quick Tunnel

**Multi-agent orchestration:**
- Visual React Flow workflow builder
- Sequential DAGs with conditional routing (equals, not_equals, contains, not_empty, is_default)
- Parallel fan-out/fan-in with safe state reducers
- Supervisor delegation (auto JSON & round_robin, allowlist enforcement, loop detection)
- Human-in-the-loop approvals
- Bounded retries and timeouts

**RAG and hybrid retrieval:**
- Document ingestion (PDF, TXT, MD, CSV, JSON, HTML)
- pgvector semantic search + dialect-safe lexical keyword search
- RRF (Reciprocal Rank Fusion) for hybrid retrieval
- Optional local reranking
- Deterministic RAG evaluation (P@K, R@K, MRR, lexical grounding)

**Evaluation and benchmarking:**
- 12 deterministic evaluators + optional Ollama LLM judge
- Immutable evaluation snapshots
- Regression comparisons
- Durable evaluation queue

**Organization governance and RBAC:**
- Organizations with RBAC (owner, admin, developer, viewer)
- Uniform 404 tenant isolation
- Last-owner protection
- Usage/quota tracking
- Append-only sanitized audit logs

**Security engineering:**
- Argon2id password hashing with complexity requirements
- JWT HS256 with revocation (per-token + per-user sentinel)
- CSRF protection (HMAC-SHA256 double-submit)
- Fail-closed production configuration
- Composite owner-scoped foreign keys
- Append-only audit log trigger
- In-memory rate limiting with bounded memory
- Prompt injection defenses (XML delimiters, breakout escaping for RAG content)

**Testing evidence:**
- 199 unique backend tests (187 passed + 12 skipped in default run; 12 passed in separate PostgreSQL integration run)
- 48/48 frontend tests passed
- Independent security review: PASS
- Independent pre-commit review: PASS

**Engineering challenges:**
- Composite owner-scoped FKs required unique constraints on parent tables
- Migration 0012 asyncpg multi-statement handling
- Sentinel-based JWT revocation with same-second edge case
- Bounded in-memory rate limiter with eviction

**Known limitations:**
- In-memory rate limiting (per-process only)
- No PostgreSQL RLS (application-level scoping)
- No refresh-token rotation
- Worker healthcheck is liveness-only
- Cloudflare Quick Tunnel is temporary
- Single-machine deployment
- Automated backup scheduling not active
- No open-source license included

**Links:** [Repository](https://github.com/devhitp/AgentFlow) | [Architecture](docs/architecture/) | [Deployment](docs/DEPLOYMENT.md)

---

### SnapSight AI — Privacy-First On-Device Screen Intelligence

**Repository:** https://github.com/devhitp/SnapSight

**What it does:** A desktop application for on-device screen intelligence — processing screen content locally without sending data to cloud services.

**Technical details:**
- PySide6 desktop application
- OCR with EasyOCR
- Local Phi-3.5 Mini GGUF model using llama.cpp
- AI orchestration and privacy-first processing
- Qualcomm NPU fallback architecture (architecture/work completed; hardware validation not verified)

---

### Other Projects

*(Include only projects with verified information. Do not invent deployment links or metrics.)*

---

## E. Education

- **Degree:** B.Tech Computer Science and Engineering
- **Institution:** Parul University / Parul Institute of Engineering & Technology
- **Expected graduation:** 2029

---

## F. Certifications

- IT Specialist – JavaScript (Certiport/Pearson VUE)
- Red Hat System Administration I (RH124 v10)
- Red Hat System Administration II (RH134 v10)

---

## G. What I Build

- AI agents and orchestration systems
- Retrieval-Augmented Generation (RAG) pipelines
- Local AI inference and on-device processing
- Full-stack web applications
- Developer tools and automation

---

## H. Contact

- **GitHub:** https://github.com/devhitp
- **LinkedIn:** https://www.linkedin.com/in/hitesh-pareek-5148a8394/
- **Email:** [TODO: Add verified public email address]

---

## I. SEO Metadata

**Homepage title:** CodeWithHitesh — AI Engineering & Software Development Portfolio

**Meta description:** B.Tech CSE student building AI agents, RAG systems, and full-stack applications. Explore projects including AgentFlow (AI agent orchestration) and SnapSight AI (privacy-first screen intelligence).

**Suggested keywords:** AI engineering, software development, LangGraph, RAG, FastAPI, Next.js, Python, TypeScript, AI agents, machine learning, portfolio

**Open Graph title:** CodeWithHitesh — AI Engineering Portfolio

**Open Graph description:** B.Tech CSE student building AI agents, RAG systems, and full-stack applications. View projects, skills, and technical writing.

---

## TODO — Missing Information

1. Verified public email address for contact section
2. SnapSight AI: verify hardware validation status for Qualcomm NPU
3. SnapSight AI: verify deployment/release status
4. Any additional projects with verified information
5. License decision for AgentFlow (currently no open-source license)
6. Website domain registration status (codewithhitesh.dev planned)
EOF
echo "done"