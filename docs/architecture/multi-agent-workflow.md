# AgentFlow — Multi-Agent Workflow

## Overview

AgentFlow supports multi-agent orchestration through LangGraph-compiled workflows. Workflows are defined as directed acyclic graphs (DAGs) with conditional routing, parallel fan-out/fan-in, supervisor delegation, and human-in-the-loop approvals.

## Multi-Agent Workflow Diagram

```mermaid
graph TB
    subgraph "Workflow Definition (React Flow)"
        Start([Start Node])
        Agent1[Agent Node A<br/>allowed_tools: calculator]
        Agent2[Agent Node B<br/>allowed_tools: current_datetime]
        Supervisor[Supervisor Node<br/>auto/round_robin delegation]
        FanOut[Parallel Fan-Out]
        FanIn[Parallel Fan-In<br/>safe state reducer]
        Approval[Human Approval Node]
        End([End Node])
    end

    Start --> Agent1
    Agent1 -->|conditional routing| Agent2
    Agent1 -->|default route| Supervisor
    Supervisor -->|delegation| FanOut
    FanOut --> Agent2
    FanOut --> Agent1
    Agent2 --> FanIn
    Agent1 --> FanIn
    FanIn --> Approval
    Approval -->|approved| End
    Approval -->|rejected| Agent1

    style Start fill:#90EE90
    style End fill:#FFB6C1
    style Approval fill:#FFD700
```

## Orchestration Capabilities

### Sequential DAGs
- Nodes connected by directed edges
- Topological execution order (Kahn's algorithm)
- Single start node, single end node

### Conditional Routing
- `equals`: exact match on state field
- `not_equals`: inequality check
- `contains`: substring/element check
- `not_empty`: non-empty validation
- `is_default`: fallback route when no condition matches
- Priority-based edge evaluation

### Parallel Fan-Out / Fan-In
- Multiple agent nodes execute concurrently
- Safe state reducers merge outputs without conflicts
- Fan-in waits for all branches before continuing

### Supervisor Delegation
- `auto` mode: JSON-based agent selection
- `round_robin` mode: sequential agent rotation
- Allowlist enforcement (supervisor can only delegate to permitted agents)
- Loop detection prevents infinite delegation cycles
- Child step lineage tracked for audit

### Human-in-the-Loop Approvals
- Workflow pauses at approval node
- Approval/rejection via API or UI
- Resume on approval, retry on rejection
- Timeout handling

### Bounded Retries & Timeouts
- Per-node retry count (configurable)
- Per-node timeout (configurable)
- Workflow-level max agent steps (default 20)
- Workflow-level max state bytes

## Validation Rules

The `WorkflowValidationService` enforces:
- Node/edge limits (max 20 nodes, 40 edges)
- Unique node keys within workflow
- Single start node, single end node
- No self-loops
- Cycle detection (DAG requirement)
- Forward reachability from start
- Backward reachability to end
- Unambiguous routing (no conflicting conditions)
- Ancestor-only template references
- Owned/active agents only

## Persistence

- Execution records created immediately at each boundary
- Step records linked to execution with sequence numbers
- Agent execution IDs linked to workflow steps
- Status tracking: pending → running → succeeded/failed/cancelled
- Error codes and messages sanitized

## Safety Limits

| Variable | Default | Purpose |
|----------|---------|---------|
| AGENTFLOW_WORKFLOW_MAX_NODES | 20 | Max nodes per workflow |
| AGENTFLOW_WORKFLOW_MAX_EDGES | 40 | Max edges per workflow |
| AGENTFLOW_WORKFLOW_MAX_AGENT_STEPS | 20 | Max agent steps per run |
| AGENTFLOW_WORKFLOW_MAX_STATE_BYTES | Configurable | Max state size |

## Template Resolution

Safe template parser (no eval/exec):
- `{{input.message}}` — workflow input
- `{{steps.<node_key>.output}}` — previous step output
- Validated against ancestor nodes only (no forward references)
```