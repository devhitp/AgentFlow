# AgentFlow — Agent Execution Flow

## Overview

This document describes the end-to-end flow when a user executes an AI agent through the AgentFlow platform.

## Agent Execution Flow Diagram

```mermaid
sequenceDiagram
    participant U as User (Browser)
    participant BFF as Next.js BFF
    participant API as FastAPI Backend
    participant Auth as Auth Service
    participant Agent as Agent Execution Service
    participant LLM as Ollama
    participant DB as PostgreSQL
    participant RAG as RAG/Knowledge Service

    U->>BFF: POST /api/agents/{id}/run
    BFF->>API: POST /api/v1/agents/{id}/run (Bearer JWT)
    API->>Auth: Validate JWT + check revocation
    Auth-->>API: User + permissions OK
    API->>Agent: Execute agent with input

    alt RAG Enabled
        Agent->>RAG: Retrieve relevant context
        RAG->>DB: pgvector semantic search
        RAG->>LLM: Embed query (nomic-embed-text)
        RAG-->>Agent: Ranked chunks + context
    end

    Agent->>LLM: Chat completion (phi3:mini)
    LLM-->>Agent: Response + tool calls

    opt Tool Calls
        Agent->>Agent: Execute tools (calculator, current_datetime)
        Agent->>LLM: Tool results → next completion
        LLM-->>Agent: Final response
    end

    Agent->>DB: Persist execution + tool calls
    Agent-->>API: Execution result
    API-->>BFF: JSON response
    BFF-->>U: Display result
```

## Step-by-Step Description

### 1. Request Initiation
- User submits input via the Agent Playground or API
- Frontend BFF proxies request with Bearer JWT from HttpOnly session cookie

### 2. Authentication & Authorization
- FastAPI decodes JWT (HS256 with jti/iss/exp/iat/sub/type/aud)
- Checks token revocation store (fail-closed on errors)
- Loads active user, verifies ownership of agent

### 3. Agent Selection & Configuration
- Agent record loaded from database (owner-scoped)
- Model, system prompt, allowed tools, and RAG settings resolved
- Per-node `allowed_tools` narrowing applied for workflow contexts

### 4. RAG Retrieval (if enabled)
- Query embedded via Ollama (nomic-embed-text)
- pgvector semantic search against knowledge base
- Optional hybrid retrieval (RRF of semantic + lexical)
- Optional local reranking
- Context chunks assembled with `UNTRUSTED REFERENCE DATA` delimiters

### 5. Model Inference
- System prompt + user input + RAG context sent to Ollama (phi3:mini)
- XML breakout escaping applied to untrusted content
- Bounded agent steps enforced (max_agent_steps)

### 6. Tool Execution (if applicable)
- LLM may request tool calls (calculator, current_datetime)
- Tools executed server-side with bounded inputs
- Results fed back to LLM for final response
- Tool calls persisted with input/output

### 7. Persistence
- Agent execution record created (status, input, output, duration)
- Tool call records linked to execution
- Execution history queryable by owner

### 8. Response Delivery
- Result returned through BFF to frontend
- Displayed in Agent Playground or workflow execution view
- Observable via operations metrics endpoint

## Safety Boundaries

- Agent steps capped server-side (AGENTFLOW_WORKFLOW_MAX_AGENT_STEPS, default 20)
- State bytes capped (AGENTFLOW_WORKFLOW_MAX_STATE_BYTES)
- Tool inputs validated and bounded
- No eval/exec in routing or template resolution
- Prompt injection defenses: XML delimiters, breakout escaping, untrusted data markers
```<|end|><|start|>Write to=assistant<|channel|>analysis <|constrain|>xml<|message|><rfl:parameter name="file_path">
D:/Coding/AgentFlow/docs/architecture/rag-pipeline.md