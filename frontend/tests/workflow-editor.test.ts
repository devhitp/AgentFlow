import assert from "node:assert/strict";
import test from "node:test";

import {
  isTerminalExecutionStatus,
  mapExecutionToNodeStates,
  pollExecutionStatus,
} from "../src/lib/workflows/execution.ts";
import {
  createHistory,
  pushHistory,
  redoHistory,
  undoHistory,
} from "../src/lib/workflows/history.ts";
import {
  buildDefaultNode,
  buildEmptyStarterFlow,
  flowToWorkflow,
  formatEdgeLabel,
  generateUniqueNodeKey,
  workflowToFlow,
} from "../src/lib/workflows/mapper.ts";
import type { EditorEdge, EditorNode } from "../src/lib/workflows/types.ts";
import { validateWorkflowGraph } from "../src/lib/workflows/validation.ts";
import type { Agent } from "../src/types/agent.ts";
import type { Workflow, WorkflowExecution } from "../src/types/workflow.ts";

const activeAgent: Agent = {
  id: "agent-1",
  owner_id: "user-1",
  name: "Researcher",
  description: "Researches topics",
  system_prompt: "Be helpful",
  provider: "ollama",
  model_name: "phi3:mini",
  temperature: 0.7,
  max_tokens: 512,
  is_active: true,
  created_at: "2026-12-24T00:00:00Z",
  updated_at: "2026-12-24T00:00:00Z",
};

const inactiveAgent: Agent = {
  ...activeAgent,
  id: "agent-2",
  name: "Archived",
  is_active: false,
};

test("workflowToFlow -> flowToWorkflow preserves nodes, templates, and conditional edges", () => {
  const wf: Workflow = {
    id: "wf-1",
    owner_id: "user-1",
    name: "Branching WF",
    description: "Conditional test",
    is_active: true,
    agent_node_count: 2,
    created_at: "2026-12-24T00:00:00Z",
    updated_at: "2026-12-24T00:00:00Z",
    nodes: [
      { key: "start", type: "start", agent_id: null, config: null },
      {
        key: "research",
        type: "agent",
        agent_id: "agent-1",
        config: { prompt_template: "Research: {{input.message}}" },
      },
      {
        key: "writer",
        type: "agent",
        agent_id: "agent-1",
        config: { prompt_template: "Write from: {{steps.research.output}}" },
      },
      { key: "end", type: "end", agent_id: null, config: null },
    ],
    edges: [
      { source: "start", target: "research", condition: null, is_default: false, priority: 0 },
      {
        source: "research",
        target: "writer",
        condition: { field: "steps.research.output", operator: "contains", value: "ready" },
        is_default: false,
        priority: 1,
      },
      { source: "research", target: "end", condition: null, is_default: true, priority: 2 },
      { source: "writer", target: "end", condition: null, is_default: false, priority: 0 },
    ],
  };

  const flow = workflowToFlow(wf, [activeAgent]);
  assert.equal(flow.nodes.length, 4);
  assert.equal(flow.edges.length, 4);

  const researchNode = flow.nodes.find((n) => n.id === "research");
  assert.equal(researchNode?.data.agentName, "Researcher");
  assert.equal(researchNode?.data.agentModel, "phi3:mini");

  const compiled = flowToWorkflow(flow.nodes, flow.edges);
  assert.equal(compiled.errors.length, 0);
  assert.deepEqual(compiled.nodes, wf.nodes);
  assert.equal(compiled.edges.length, 4);
  assert.equal(compiled.edges[1].condition?.operator, "contains");
  assert.equal(compiled.edges[1].condition?.value, "ready");
  assert.equal(compiled.edges[1].priority, 1);
  assert.equal(compiled.edges[2].is_default, true);

  // Start and end nodes must never emit config or agent_id to backend.
  const startNode = compiled.nodes.find((n) => n.type === "start");
  assert.equal(startNode?.config, null);
  assert.equal(startNode?.agent_id, null);

  const issues = validateWorkflowGraph(flow.nodes, flow.edges, [activeAgent]);
  assert.equal(issues.filter((i) => i.severity === "error").length, 0);
});

test("visual condition node compiles cleanly into backend conditional edges", () => {
  const start = buildDefaultNode("start", { x: 0, y: 0 }, []);
  const a1 = {
    ...buildDefaultNode("agent", { x: 200, y: 0 }, [start]),
    data: {
      ...buildDefaultNode("agent", { x: 200, y: 0 }, [start]).data,
      agentId: "agent-1",
      promptTemplate: "{{input.message}}",
    },
  };
  const router = buildDefaultNode("condition", { x: 400, y: 0 }, [start, a1]);
  const end = buildDefaultNode("end", { x: 650, y: 0 }, [start, a1, router]);
  const a2 = {
    ...buildDefaultNode("agent", { x: 650, y: 150 }, [start, a1, router, end]),
    data: {
      ...buildDefaultNode("agent", { x: 650, y: 150 }, [start, a1, router, end]).data,
      agentId: "agent-1",
      promptTemplate: "{{steps.agent_1.output}}",
    },
  };

  const nodes: EditorNode[] = [start, a1, router, a2, end];
  const edges: EditorEdge[] = [
    { id: "e1", source: "start", target: "agent_1", data: { priority: 0 } },
    { id: "e2", source: "agent_1", target: "condition_1", data: { priority: 0 } },
    {
      id: "e3",
      source: "condition_1",
      target: "agent_2",
      data: {
        hasCondition: true,
        field: "steps.agent_1.output",
        operator: "contains",
        value: "detail",
        priority: 0,
      },
    },
    {
      id: "e4",
      source: "condition_1",
      target: "end",
      data: { isDefault: true, priority: 1 },
    },
    { id: "e5", source: "agent_2", target: "end", data: { priority: 0 } },
  ];

  const compiled = flowToWorkflow(nodes, edges);
  assert.equal(compiled.errors.length, 0);
  // Condition node is omitted from backend node list.
  assert.equal(compiled.nodes.length, 4);
  assert.equal(compiled.nodes.some((n) => n.key === "condition_1"), false);

  const branchA = compiled.edges.find((e) => e.source === "agent_1" && e.target === "agent_2");
  const branchDefault = compiled.edges.find((e) => e.source === "agent_1" && e.target === "end");
  assert.equal(branchA?.condition?.operator, "contains");
  assert.equal(branchA?.condition?.value, "detail");
  assert.equal(branchDefault?.is_default, true);

  const issues = validateWorkflowGraph(nodes, edges, [activeAgent]);
  assert.equal(issues.filter((i) => i.severity === "error").length, 0);
});

test("validateWorkflowGraph catches cycles, self-loops, inactive agents, and bad templates", () => {
  const start = buildDefaultNode("start", { x: 0, y: 0 }, []);
  const a1: EditorNode = {
    ...buildDefaultNode("agent", { x: 200, y: 0 }, [start]),
    data: {
      ...buildDefaultNode("agent", { x: 200, y: 0 }, [start]).data,
      agentId: "agent-2", // inactive
      promptTemplate: "Use {{steps.agent_2.output}} and {{bad.ref}}",
    },
  };
  const a2: EditorNode = {
    ...buildDefaultNode("agent", { x: 400, y: 0 }, [start, a1]),
    data: {
      ...buildDefaultNode("agent", { x: 400, y: 0 }, [start, a1]).data,
      agentId: "agent-1",
      promptTemplate: "{{unclosed",
    },
  };
  const end = buildDefaultNode("end", { x: 600, y: 0 }, [start, a1, a2]);

  const edges: EditorEdge[] = [
    { id: "e1", source: "start", target: "agent_1", data: { priority: 0 } },
    { id: "e2", source: "agent_1", target: "agent_2", data: { priority: 0 } },
    { id: "e3", source: "agent_2", target: "agent_1", data: { priority: 0 } }, // cycle
    { id: "e4", source: "agent_2", target: "end", data: { priority: 0 } },
    { id: "e5", source: "agent_1", target: "agent_1", data: { priority: 0 } }, // self-loop
  ];

  const issues = validateWorkflowGraph([start, a1, a2, end], edges, [activeAgent, inactiveAgent]);
  const ids = issues.map((i) => i.id);
  assert.ok(ids.some((id) => id.includes("inactive-agent")));
  assert.ok(ids.some((id) => id.includes("cycle-detected")));
  assert.ok(ids.some((id) => id.includes("self-loop")));
  assert.ok(ids.some((id) => id.includes("unsupported-tpl") || id.includes("malformed-tpl")));
});

test("generateUniqueNodeKey and formatEdgeLabel behave deterministically", () => {
  const starter = buildEmptyStarterFlow();
  assert.equal(generateUniqueNodeKey("agent", starter.nodes), "agent_1");
  assert.equal(generateUniqueNodeKey("start", starter.nodes), "start_1");
  assert.equal(formatEdgeLabel({ isDefault: true, priority: 0 }), "default");
  assert.equal(
    formatEdgeLabel({ hasCondition: true, operator: "contains", value: "ok", priority: 2 }),
    'contains "ok" (p=2)'
  );
  assert.equal(
    formatEdgeLabel({ hasCondition: true, operator: "not_empty", priority: 0 }),
    "not_empty"
  );
});

test("undo/redo history enforces bounds and clears future on new push", () => {
  const initial = buildEmptyStarterFlow();
  let h = createHistory(initial);
  const a1 = buildDefaultNode("agent", { x: 200, y: 100 }, initial.nodes);
  h = pushHistory(h, { nodes: [...initial.nodes, a1], edges: [] }, 3);
  assert.equal(h.present.nodes.length, 3);
  assert.equal(h.past.length, 1);

  h = undoHistory(h);
  assert.equal(h.present.nodes.length, 2);
  assert.equal(h.future.length, 1);

  h = redoHistory(h);
  assert.equal(h.present.nodes.length, 3);

  // New push clears future
  h = undoHistory(h);
  const a2 = buildDefaultNode("end", { x: 300, y: 200 }, initial.nodes);
  h = pushHistory(h, { nodes: [...initial.nodes, a2], edges: [] }, 3);
  assert.equal(h.future.length, 0);

  // Respects maxEntries cap
  for (let i = 0; i < 6; i += 1) {
    h = pushHistory(h, { nodes: [...initial.nodes], edges: [] }, 3);
  }
  assert.equal(h.past.length, 3);
});

test("mapExecutionToNodeStates maps persisted backend steps accurately", () => {
  const start = buildDefaultNode("start", { x: 0, y: 0 }, []);
  const a1 = buildDefaultNode("agent", { x: 200, y: 0 }, [start]);
  const a2 = buildDefaultNode("agent", { x: 400, y: 0 }, [start, a1]);
  const end = buildDefaultNode("end", { x: 600, y: 0 }, [start, a1, a2]);
  const nodes = [start, a1, a2, end];

  const exec: WorkflowExecution = {
    id: "exec-1",
    workflow_id: "wf-1",
    owner_id: "user-1",
    status: "failed",
    input_json: { message: "go" },
    output_json: null,
    current_node_key: "agent_2",
    total_nodes: 2,
    completed_nodes: 1,
    error_code: "agent_failed",
    error_message: "boom",
    duration_ms: 420,
    started_at: "2026-12-24T00:00:00Z",
    completed_at: "2026-12-24T00:00:01Z",
    created_at: "2026-12-24T00:00:00Z",
    steps: [
      {
        id: "s1",
        workflow_execution_id: "exec-1",
        node_key: "agent_1",
        agent_id: "agent-1",
        agent_name: "Researcher",
        agent_execution_id: "ae-1",
        sequence_number: 1,
        status: "succeeded",
        input_json: { prompt: "go" },
        output_json: { response: "ok" },
        duration_ms: 200,
        error_code: null,
        error_message: null,
        started_at: "2026-12-24T00:00:00Z",
        completed_at: "2026-12-24T00:00:00Z",
      },
      {
        id: "s2",
        workflow_execution_id: "exec-1",
        node_key: "agent_2",
        agent_id: "agent-1",
        agent_name: "Researcher",
        agent_execution_id: null,
        sequence_number: 2,
        status: "failed",
        input_json: { prompt: "ok" },
        output_json: null,
        duration_ms: 220,
        error_code: "timeout",
        error_message: "Timed out",
        started_at: "2026-12-24T00:00:00Z",
        completed_at: "2026-12-24T00:00:01Z",
      },
    ],
  };

  const states = mapExecutionToNodeStates(exec, nodes);
  assert.equal(states.start.status, "succeeded");
  assert.equal(states.agent_1.status, "succeeded");
  assert.equal(states.agent_1.durationMs, 200);
  assert.equal(states.agent_2.status, "failed");
  assert.equal(states.agent_2.step?.error_code, "timeout");
  assert.equal(states.end.status, "idle");

  assert.equal(isTerminalExecutionStatus("succeeded"), true);
  assert.equal(isTerminalExecutionStatus("failed"), true);
  assert.equal(isTerminalExecutionStatus("cancelled"), true);
  assert.equal(isTerminalExecutionStatus("running"), false);
  assert.equal(isTerminalExecutionStatus("pending"), false);
});

test("pollExecutionStatus stops on terminal state and respects AbortController", async () => {
  const controller = new AbortController();
  const seen: string[] = [];
  let calls = 0;

  const baseExec: WorkflowExecution = {
    id: "exec-poll",
    workflow_id: "wf-1",
    owner_id: "u1",
    status: "running",
    input_json: { message: "hi" },
    output_json: null,
    current_node_key: "agent_1",
    total_nodes: 1,
    completed_nodes: 0,
    error_code: null,
    error_message: null,
    duration_ms: null,
    started_at: null,
    completed_at: null,
    created_at: "2026-12-24T00:00:00Z",
    steps: [],
  };

  const finalExec = await pollExecutionStatus({
    executionId: "exec-poll",
    intervalMs: 5,
    maxBackoffMs: 10,
    signal: controller.signal,
    fetchExecution: async () => {
      calls += 1;
      if (calls === 1) throw new Error("transient network hiccup");
      if (calls === 2) return { ...baseExec, status: "running" };
      return { ...baseExec, status: "succeeded" };
    },
    onUpdate: (exec) => seen.push(exec.status),
  });

  assert.equal(finalExec?.status, "succeeded");
  assert.deepEqual(seen, ["running", "succeeded"]);
  assert.equal(calls, 3);

  // Abort test
  const abortController = new AbortController();
  abortController.abort();
  const aborted = await pollExecutionStatus({
    executionId: "exec-poll",
    intervalMs: 5,
    signal: abortController.signal,
    fetchExecution: async () => baseExec,
    onUpdate: () => {},
  });
  assert.equal(aborted, null);
});

test("approval node roundtrips cleanly and maps awaiting_approval/cancelled states", () => {
  const start = buildDefaultNode("start", { x: 0, y: 0 }, []);
  const agent = {
    ...buildDefaultNode("agent", { x: 200, y: 0 }, [start]),
    data: {
      ...buildDefaultNode("agent", { x: 200, y: 0 }, [start]).data,
      agentId: "agent-1",
      promptTemplate: "{{input.message}}",
    },
  };
  const approval = {
    ...buildDefaultNode("approval", { x: 400, y: 0 }, [start, agent]),
    data: {
      ...buildDefaultNode("approval", { x: 400, y: 0 }, [start, agent]).data,
      label: "Security Review",
      instructions: "Check output before release",
      contextTemplate: "{{steps.agent_1.output}}",
      timeoutSeconds: 3600,
    },
  };
  const end = buildDefaultNode("end", { x: 600, y: 0 }, [start, agent, approval]);
  const edges: EditorEdge[] = [
    { id: "e1", source: "start", target: "agent_1", data: { priority: 0 } },
    { id: "e2", source: "agent_1", target: "approval_1", data: { priority: 0 } },
    { id: "e3", source: "approval_1", target: "end", data: { priority: 0 } },
  ];

  const compiled = flowToWorkflow([start, agent, approval, end], edges);
  assert.equal(compiled.errors.length, 0);
  const compiledApproval = compiled.nodes.find((n) => n.type === "approval");
  assert.ok(compiledApproval);
  assert.equal(compiledApproval?.agent_id, null);
  assert.equal(compiledApproval?.config?.display_name, "Security Review");
  assert.equal(compiledApproval?.config?.context_template, "{{steps.agent_1.output}}");
  assert.equal(compiledApproval?.config?.timeout_seconds, 3600);

  const issues = validateWorkflowGraph([start, agent, approval, end], edges, [activeAgent]);
  assert.equal(issues.filter((i) => i.severity === "error").length, 0);

  // Deserializing back into React Flow preserves approval config fields.
  const roundtrip = workflowToFlow(
    {
      id: "wf-hitl",
      owner_id: "user-1",
      name: "HITL",
      description: null,
      is_active: true,
      agent_node_count: 1,
      created_at: "2026-12-25T00:00:00Z",
      updated_at: "2026-12-25T00:00:00Z",
      nodes: compiled.nodes,
      edges: compiled.edges,
    },
    [activeAgent]
  );
  const rtApproval = roundtrip.nodes.find((n) => n.type === "approval");
  assert.equal(rtApproval?.data.label, "Security Review");
  assert.equal(rtApproval?.data.timeoutSeconds, 3600);

  const pausedExec: WorkflowExecution = {
    id: "exec-paused",
    workflow_id: "wf-hitl",
    owner_id: "user-1",
    status: "awaiting_approval",
    input_json: { message: "go" },
    output_json: null,
    current_node_key: "approval_1",
    total_nodes: 2,
    completed_nodes: 1,
    error_code: null,
    error_message: null,
    duration_ms: null,
    started_at: "2026-12-25T00:00:00Z",
    completed_at: null,
    created_at: "2026-12-25T00:00:00Z",
    steps: [
      {
        id: "s1",
        workflow_execution_id: "exec-paused",
        node_key: "agent_1",
        agent_id: "agent-1",
        agent_name: "Researcher",
        agent_execution_id: null,
        sequence_number: 1,
        status: "succeeded",
        input_json: null,
        output_json: { response: "draft" },
        duration_ms: 100,
        error_code: null,
        error_message: null,
        started_at: "2026-12-25T00:00:00Z",
        completed_at: "2026-12-25T00:00:00Z",
      },
      {
        id: "s2",
        workflow_execution_id: "exec-paused",
        node_key: "approval_1",
        agent_id: null,
        agent_name: null,
        agent_execution_id: null,
        sequence_number: 2,
        status: "awaiting_approval",
        input_json: null,
        output_json: null,
        duration_ms: null,
        error_code: null,
        error_message: null,
        started_at: "2026-12-25T00:00:00Z",
        completed_at: null,
      },
    ],
  };

  const mapped = mapExecutionToNodeStates(pausedExec, roundtrip.nodes);
  assert.equal(mapped.agent_1.status, "succeeded");
  assert.equal(mapped.approval_1.status, "awaiting_approval");
  assert.equal(mapped.end.status, "idle");
});

test("supervisor node and parallel fan-out roundtrip cleanly", () => {
  const leadAgent: Agent = { ...activeAgent, id: "sup-1", name: "Lead" };
  const workerAgent: Agent = { ...activeAgent, id: "wrk-1", name: "Worker" };
  const agents = [leadAgent, workerAgent];
  const wf: Workflow = {
    id: "wf-s12",
    owner_id: "u1",
    name: "Multi-agent",
    description: null,
    is_active: true,
    agent_node_count: 2,
    created_at: "2026-12-26T00:00:00Z",
    updated_at: "2026-12-26T00:00:00Z",
    nodes: [
      { key: "start", type: "start", agent_id: null, config: null },
      {
        key: "lead",
        type: "supervisor",
        agent_id: "sup-1",
        config: {
          delegate_agent_ids: ["wrk-1"],
          max_delegations: 2,
          delegation_strategy: "round_robin",
        },
      },
      { key: "b1", type: "agent", agent_id: "wrk-1", config: { allowed_tools: ["calculator"] } },
      { key: "end", type: "end", agent_id: null, config: null },
    ],
    edges: [
      { source: "start", target: "lead", condition: null, is_default: false, priority: 0 },
      { source: "start", target: "b1", condition: null, is_default: false, priority: 0 },
      { source: "lead", target: "end", condition: null, is_default: false, priority: 0 },
      { source: "b1", target: "end", condition: null, is_default: false, priority: 0 },
    ],
  };

  const flow = workflowToFlow(wf, agents);
  const compiled = flowToWorkflow(flow.nodes, flow.edges);
  assert.equal(compiled.errors.length, 0);
  const lead = compiled.nodes.find((n) => n.key === "lead");
  assert.equal(lead?.type, "supervisor");
  assert.deepEqual(lead?.config?.delegate_agent_ids, ["wrk-1"]);
  assert.equal(lead?.config?.delegation_strategy, "round_robin");
  const issues = validateWorkflowGraph(flow.nodes, flow.edges, agents);
  assert.equal(
    issues.filter((i) => i.severity === "error").length,
    0,
    JSON.stringify(issues)
  );
});
