# AgentFlow — Demo Script (3-5 Minutes)

## Preparation Checklist

- [ ] Ensure Docker Compose services are running (postgres, api, worker, frontend)
- [ ] Ensure Ollama is running on host with phi3:mini and nomic-embed-text (verified available)
- [ ] Open browser to http://localhost:3000
- [ ] Log in with demo admin account (use a dedicated demo email, not personal)
- [ ] Set browser to 1920x1080 viewport
- [ ] Close unnecessary browser tabs
- [ ] Disable notifications
- [ ] Verify all services healthy before recording

## Verified UI Routes

| Route | Page | Available |
|-------|------|-----------|
| / | Dashboard | Yes |
| /agents | Agent list | Yes |
| /agents/new | Agent creation | Yes |
| /agents/[id]/playground | Agent execution | Yes |
| /workflows | Workflow list | Yes |
| /workflows/new | Workflow builder | Yes |
| /workflows/[id]/run | Workflow execution | Yes |
| /knowledge | Knowledge base | Yes |
| /evaluations | Evaluation runs | Yes |
| /governance | Organization/RBAC | Yes |
| /operations | Monitoring/metrics | Yes |
| /approvals | Human approvals | Yes |

## Demo Sequence

### 1. Introduction (15s)
**Narration:** "AgentFlow is an AI agent management and orchestration platform. It lets you create, configure, execute, and evaluate AI agents — all running locally with Docker and Ollama."

**Action:** Show dashboard/overview page at http://localhost:3000.

### 2. Problem Statement (20s)
**Narration:** "Building AI agents is easy. Managing them in production is hard — you need orchestration, RAG, evaluation, governance, and observability. AgentFlow provides all of these in one platform."

### 3. Architecture Overview (30s)
**Narration:** "AgentFlow runs four Docker containers — frontend, API, worker, and PostgreSQL with pgvector. Ollama runs on the host for local LLM inference. The backend uses FastAPI and LangGraph, the frontend uses Next.js 16."

**Action:** Explain verbally or show architecture diagram from docs/architecture/.

### 4. Agent Creation & Execution (40s)
**Narration:** "Let me create an agent and run it."
**Action:**
1. Navigate to /agents
2. Click "New Agent"
3. Configure: name, model (phi3:mini), system prompt
4. Save agent
5. Open playground (via agent detail page)
6. Enter a prompt, execute
7. Show response

**Expected output:** Agent responds with generated text.
**Fallback:** If Ollama is slow, use a short prompt ("Say hello"). If inference fails, show a pre-created agent execution from history.

### 5. Multi-Agent Orchestration (40s)
**Narration:** "AgentFlow supports multi-agent workflows with parallel fan-out, supervisor delegation, and conditional routing."
**Action:**
1. Navigate to /workflows
2. Show an existing workflow or create a simple 2-agent workflow
3. Execute workflow via /workflows/[id]/run
4. Show step-by-step execution trace

**Expected output:** Workflow completes with multiple agent steps.
**Fallback:** If workflow execution fails, show a completed workflow execution from history.

### 6. RAG Demonstration (40s)
**Narration:** "Knowledge bases use pgvector for semantic search with hybrid retrieval."
**Action:**
1. Navigate to /knowledge
2. Show an existing document in the knowledge base
3. Query with an agent that has RAG enabled
4. Show retrieved context in the response

**Expected output:** Agent response references uploaded document content.
**Fallback:** If RAG returns no results, show a pre-ingested document and explain the retrieval pipeline verbally.

### 7. Evaluation & Monitoring (30s)
**Narration:** "Built-in evaluation with 12 deterministic evaluators and system observability."
**Action:**
1. Navigate to /evaluations
2. Show evaluation run results
3. Navigate to /operations
4. Show metrics and health status

**Expected output:** Evaluation scores and system metrics displayed.
**Fallback:** If no evaluation runs exist, show the evaluation creation form and explain the capability.

### 8. Organization & RBAC (30s)
**Narration:** "Enterprise governance with organizations, RBAC roles, quotas, and audit logs."
**Action:**
1. Navigate to /governance
2. Show organization structure
3. Show RBAC roles
4. Show audit log entries

**Expected output:** Organization and role management UI.
**Fallback:** If no organization exists, show the creation form and explain the governance model.

### 9. Closing (15s)
**Narration:** "AgentFlow runs entirely locally with Docker and Ollama. It includes 199 backend tests and 48 frontend tests. Check it out on GitHub at github.com/devhitp/AgentFlow."

## Recording Checklist

- [ ] Screen recording software ready (OBS, etc.)
- [ ] Audio microphone tested
- [ ] Browser at 1920x1080
- [ ] Demo account prepared (dedicated, not personal)
- [ ] Demo data prepared (safe placeholder content only)
- [ ] No sensitive information visible (no real emails, tokens, passwords)
- [ ] Recording saved as MP4
- [ ] Duration between 3-5 minutes

## Privacy Checklist

- [ ] No real email addresses visible
- [ ] No API keys or tokens visible
- [ ] No database passwords visible
- [ ] No personal file paths visible
- [ ] Demo uses safe placeholder data only
- [ ] No production data shown

## Notes on Licensing

No open-source license file currently exists in the repository. The project should not be described as "open source" until a license is added.
