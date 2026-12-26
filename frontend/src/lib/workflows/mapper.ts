import type { Agent } from "@/types/agent";
import type { ConditionOperator, Workflow, WorkflowEdge } from "@/types/workflow";

import type {
  EditorEdge,
  EditorEdgeData,
  EditorNode,
  EditorNodeData,
  EditorNodeType,
  FlowCompilationResult,
  ValidationIssue,
} from "./types.ts";

const COLUMN_SPACING = 300;
const ROW_SPACING = 150;
const START_X = 80;
const START_Y = 120;

export function formatEdgeLabel(data: Pick<EditorEdgeData, "hasCondition" | "isDefault" | "field" | "operator" | "value" | "priority">): string {
  if (data.isDefault) {
    return "default";
  }
  if (!data.hasCondition || !data.operator) {
    return "";
  }
  const valuePart = data.operator === "not_empty" ? "" : ` "${data.value ?? ""}"`;
  const priorityPart = data.priority > 0 ? ` (p=${data.priority})` : "";
  return `${data.operator}${valuePart}${priorityPart}`;
}

export function generateUniqueNodeKey(
  prefix: EditorNodeType,
  existingNodes: readonly EditorNode[]
): string {
  const used = new Set(existingNodes.map((n) => n.data.key));
  if (prefix === "start" && !used.has("start")) return "start";
  if (prefix === "end" && !used.has("end")) return "end";

  let counter = 1;
  while (used.has(`${prefix}_${counter}`)) {
    counter += 1;
  }
  return `${prefix}_${counter}`;
}

export function buildDefaultNode(
  type: EditorNodeType,
  position: { x: number; y: number },
  existingNodes: readonly EditorNode[]
): EditorNode {
  const key = generateUniqueNodeKey(type, existingNodes);
  const labelMap: Record<EditorNodeType, string> = {
    start: "Start",
    agent: "Agent",
    approval: "Approval",
    supervisor: "Supervisor",
    condition: "Condition",
    end: "End",
  };
  const data: EditorNodeData = {
    nodeType: type,
    key,
    label: labelMap[type],
    description:
      type === "start"
        ? "Workflow input entry point"
        : type === "end"
          ? "Final workflow output"
          : type === "approval"
            ? "Pause workflow for human review"
            : type === "supervisor"
              ? "Coordinate and delegate tasks across worker agents"
              : type === "condition"
                ? "Route branches using backend condition DSL"
                : undefined,
    agentId: null,
    promptTemplate: type === "agent" || type === "supervisor" ? "{{input.message}}" : undefined,
    maxRetries: type === "agent" || type === "supervisor" ? 0 : null,
    allowedTools: [],
    delegateAgentIds: type === "supervisor" ? [] : undefined,
    maxDelegations: type === "supervisor" ? 3 : null,
    delegationStrategy: type === "supervisor" ? "auto" : undefined,
    instructions:
      type === "approval"
        ? "Review the previous output and approve or reject continuation."
        : type === "supervisor"
          ? "Delegate sub-tasks to the best worker agent and synthesize the final answer."
          : undefined,
    contextTemplate: type === "approval" ? "" : undefined,
    timeoutSeconds: type === "approval" ? null : undefined,
    conditionField: type === "condition" ? "last_output" : undefined,
    conditionOperator: type === "condition" ? "contains" : undefined,
    conditionValue: type === "condition" ? "" : undefined,
    executionStatus: "idle",
  };
  return {
    id: key,
    type,
    position,
    data,
  };
}

function computeLayeredPositions(
  nodeKeys: string[],
  edges: readonly WorkflowEdge[]
): Map<string, { x: number; y: number }> {
  const keySet = new Set(nodeKeys);
  const inDegree = new Map<string, number>();
  const adj = new Map<string, string[]>();
  const depth = new Map<string, number>();

  for (const key of nodeKeys) {
    inDegree.set(key, 0);
    adj.set(key, []);
    depth.set(key, 0);
  }
  for (const edge of edges) {
    if (!keySet.has(edge.source) || !keySet.has(edge.target)) continue;
    adj.get(edge.source)!.push(edge.target);
    inDegree.set(edge.target, (inDegree.get(edge.target) ?? 0) + 1);
  }

  const queue: string[] = [];
  for (const [key, deg] of inDegree.entries()) {
    if (deg === 0) queue.push(key);
  }

  while (queue.length > 0) {
    const current = queue.shift()!;
    const currentDepth = depth.get(current) ?? 0;
    for (const target of adj.get(current) ?? []) {
      const nextDepth = Math.max(depth.get(target) ?? 0, currentDepth + 1);
      depth.set(target, nextDepth);
      const remaining = (inDegree.get(target) ?? 1) - 1;
      inDegree.set(target, remaining);
      if (remaining === 0) queue.push(target);
    }
  }

  const columns = new Map<number, string[]>();
  for (const key of nodeKeys) {
    const col = depth.get(key) ?? 0;
    const list = columns.get(col) ?? [];
    list.push(key);
    columns.set(col, list);
  }

  const positions = new Map<string, { x: number; y: number }>();
  for (const [col, keys] of columns.entries()) {
    keys.forEach((key, rowIdx) => {
      positions.set(key, {
        x: START_X + col * COLUMN_SPACING,
        y: START_Y + rowIdx * ROW_SPACING,
      });
    });
  }
  return positions;
}

export function workflowToFlow(
  workflow: Workflow,
  agents: readonly Agent[] = []
): { nodes: EditorNode[]; edges: EditorEdge[] } {
  const agentMap = new Map(agents.map((a) => [a.id, a]));
  const positions = computeLayeredPositions(
    workflow.nodes.map((n) => n.key),
    workflow.edges
  );

  const nodes: EditorNode[] = workflow.nodes.map((node) => {
    const agent = node.agent_id ? agentMap.get(node.agent_id) : undefined;
    const pos = positions.get(node.key) ?? { x: START_X, y: START_Y };
    const defaultLabel =
      node.type === "start"
        ? "Start"
        : node.type === "end"
          ? "End"
          : node.type === "approval"
            ? node.config?.display_name || node.key
            : agent?.name ?? node.key;

    return {
      id: node.key,
      type: node.type,
      position: pos,
      data: {
        nodeType: node.type,
        key: node.key,
        label: defaultLabel,
        description:
          node.type === "start"
            ? "Workflow input entry point"
            : node.type === "end"
              ? "Final workflow output"
              : node.type === "approval"
                ? node.config?.description ?? "Pause workflow for human review"
                : undefined,
        agentId: node.agent_id ?? null,
        agentName: agent?.name ?? null,
        agentProvider: agent?.provider ?? null,
        agentModel: agent?.model_name ?? null,
        agentIsActive: agent?.is_active ?? null,
        promptTemplate: node.config?.prompt_template ?? "",
        maxRetries: node.config?.max_retries ?? 0,
        allowedTools: node.config?.allowed_tools ?? [],
        delegateAgentIds: node.config?.delegate_agent_ids ?? [],
        maxDelegations: node.config?.max_delegations ?? 3,
        delegationStrategy: node.config?.delegation_strategy ?? "auto",
        instructions: node.config?.instructions ?? "",
        contextTemplate: node.config?.context_template ?? "",
        timeoutSeconds: node.config?.timeout_seconds ?? null,
        executionStatus: "idle",
      },
    };
  });

  const edges: EditorEdge[] = workflow.edges.map((edge, idx) => {
    const rawCond = edge.condition;
    const isDefault = Boolean(edge.is_default || rawCond?.is_default);
    const hasCondition = Boolean(rawCond && !isDefault && rawCond.operator);
    const edgeData: EditorEdgeData = {
      field: rawCond?.field,
      operator: rawCond?.operator as ConditionOperator | undefined,
      value: rawCond?.value ?? null,
      isDefault,
      priority: edge.priority ?? 0,
      hasCondition,
    };
    edgeData.label = formatEdgeLabel(edgeData);
    return {
      id: `edge_${edge.source}__${edge.target}__${idx}`,
      source: edge.source,
      target: edge.target,
      type: "smoothstep",
      label: edgeData.label || undefined,
      data: edgeData,
    };
  });

  return { nodes, edges };
}

export function buildEmptyStarterFlow(): { nodes: EditorNode[]; edges: EditorEdge[] } {
  const startNode = buildDefaultNode("start", { x: 80, y: 180 }, []);
  const endNode = buildDefaultNode("end", { x: 640, y: 180 }, [startNode]);
  return { nodes: [startNode, endNode], edges: [] };
}

export function flowToWorkflow(
  nodes: readonly EditorNode[],
  edges: readonly EditorEdge[]
): FlowCompilationResult {
  const errors: ValidationIssue[] = [];
  const conditionNodes = nodes.filter((n) => n.data.nodeType === "condition");
  const conditionIds = new Set(conditionNodes.map((n) => n.id));
  const nodeById = new Map(nodes.map((n) => [n.id, n]));

  // Compile visual condition router nodes directly into backend conditional edges.
  const compiledEdges: WorkflowEdge[] = [];
  const routerIncoming = new Map<string, EditorEdge[]>();
  const routerOutgoing = new Map<string, EditorEdge[]>();

  for (const edge of edges) {
    if (conditionIds.has(edge.target)) {
      const list = routerIncoming.get(edge.target) ?? [];
      list.push(edge);
      routerIncoming.set(edge.target, list);
    }
    if (conditionIds.has(edge.source)) {
      const list = routerOutgoing.get(edge.source) ?? [];
      list.push(edge);
      routerOutgoing.set(edge.source, list);
    }
  }

  for (const router of conditionNodes) {
    const incoming = routerIncoming.get(router.id) ?? [];
    const outgoing = routerOutgoing.get(router.id) ?? [];
    if (incoming.length !== 1) {
      errors.push({
        id: `cond-in-${router.id}`,
        severity: "error",
        message: `Condition node '${router.data.key}' must have exactly one incoming edge.`,
        nodeId: router.id,
      });
      continue;
    }
    if (outgoing.length < 1) {
      errors.push({
        id: `cond-out-${router.id}`,
        severity: "error",
        message: `Condition node '${router.data.key}' must connect to at least one target node.`,
        nodeId: router.id,
      });
      continue;
    }
    const upstreamEdge = incoming[0];
    if (conditionIds.has(upstreamEdge.source)) {
      errors.push({
        id: `cond-chain-${router.id}`,
        severity: "error",
        message: `Condition node '${router.data.key}' cannot directly follow another condition node.`,
        nodeId: router.id,
      });
      continue;
    }
    const upstreamKey = nodeById.get(upstreamEdge.source)?.data.key ?? upstreamEdge.source;

    outgoing.forEach((outEdge, idx) => {
      if (conditionIds.has(outEdge.target)) {
        errors.push({
          id: `cond-target-${outEdge.id}`,
          severity: "error",
          message: `Condition node '${router.data.key}' must target a start/agent/end node.`,
          edgeId: outEdge.id,
          nodeId: router.id,
        });
        return;
      }
      const targetKey = nodeById.get(outEdge.target)?.data.key ?? outEdge.target;
      const edgeData = outEdge.data;
      const isDefault = Boolean(edgeData?.isDefault);
      const priority = edgeData?.priority ?? idx;
      if (isDefault) {
        compiledEdges.push({
          source: upstreamKey,
          target: targetKey,
          condition: { field: "last_output", operator: "not_empty", value: null, is_default: true },
          is_default: true,
          priority,
        });
      } else {
        const field = edgeData?.field || router.data.conditionField || "last_output";
        const operator = (edgeData?.operator || router.data.conditionOperator || "contains") as ConditionOperator;
        const value =
          operator === "not_empty"
            ? null
            : edgeData?.value ?? router.data.conditionValue ?? "";
        compiledEdges.push({
          source: upstreamKey,
          target: targetKey,
          condition: { field, operator, value, is_default: false },
          is_default: false,
          priority,
        });
      }
    });
  }

  for (const edge of edges) {
    if (conditionIds.has(edge.source) || conditionIds.has(edge.target)) continue;
    const sourceKey = nodeById.get(edge.source)?.data.key ?? edge.source;
    const targetKey = nodeById.get(edge.target)?.data.key ?? edge.target;
    const edgeData = edge.data;
    const isDefault = Boolean(edgeData?.isDefault);
    const hasCondition = Boolean(edgeData?.hasCondition && !isDefault && edgeData?.operator);
    const priority = edgeData?.priority ?? 0;

    compiledEdges.push({
      source: sourceKey,
      target: targetKey,
      condition: isDefault
        ? null
        : hasCondition && edgeData?.operator
          ? {
              field: edgeData.field || "last_output",
              operator: edgeData.operator,
              value: edgeData.operator === "not_empty" ? null : edgeData.value ?? "",
              is_default: false,
            }
          : null,
      is_default: isDefault,
      priority,
    });
  }

  const backendNodes = nodes
    .filter((n) => n.data.nodeType !== "condition")
    .map((node) => {
      if (node.data.nodeType === "start" || node.data.nodeType === "end") {
        // Backend strictly rejects agent_id or config on start/end nodes.
        return {
          key: node.data.key.trim(),
          type: node.data.nodeType,
          agent_id: null,
          config: null,
        };
      }
      if (node.data.nodeType === "approval") {
        const displayName = node.data.label.trim() || node.data.key.trim();
        const description = node.data.description?.trim() || null;
        const instructions = node.data.instructions?.trim() || null;
        const contextTemplate = node.data.contextTemplate?.trim() || null;
        const timeoutSeconds =
          typeof node.data.timeoutSeconds === "number" && node.data.timeoutSeconds >= 10
            ? node.data.timeoutSeconds
            : null;
        return {
          key: node.data.key.trim(),
          type: "approval" as const,
          agent_id: null,
          config: {
            display_name: displayName,
            description,
            instructions,
            context_template: contextTemplate,
            timeout_seconds: timeoutSeconds,
          },
        };
      }
      if (node.data.nodeType === "supervisor") {
        const trimmedTemplate = node.data.promptTemplate?.trim() ?? "";
        const instructions = node.data.instructions?.trim() || null;
        const delegateIds = node.data.delegateAgentIds ?? [];
        const maxDelegations =
          typeof node.data.maxDelegations === "number" && node.data.maxDelegations >= 1
            ? node.data.maxDelegations
            : 3;
        const maxRetries =
          typeof node.data.maxRetries === "number" && node.data.maxRetries >= 0
            ? node.data.maxRetries
            : null;
        const timeoutSeconds =
          typeof node.data.timeoutSeconds === "number" && node.data.timeoutSeconds >= 1
            ? node.data.timeoutSeconds
            : null;
        const allowedTools =
          node.data.allowedTools && node.data.allowedTools.length > 0
            ? node.data.allowedTools
            : null;
        return {
          key: node.data.key.trim(),
          type: "supervisor" as const,
          agent_id: node.data.agentId ?? null,
          config: {
            prompt_template: trimmedTemplate || null,
            instructions,
            delegate_agent_ids: delegateIds,
            max_delegations: maxDelegations,
            delegation_strategy: node.data.delegationStrategy ?? "auto",
            max_retries: maxRetries,
            timeout_seconds: timeoutSeconds,
            allowed_tools: allowedTools,
          },
        };
      }
      const trimmedTemplate = node.data.promptTemplate?.trim() ?? "";
      const agentRetries =
        typeof node.data.maxRetries === "number" && node.data.maxRetries > 0
          ? node.data.maxRetries
          : null;
      const agentTimeout =
        typeof node.data.timeoutSeconds === "number" && node.data.timeoutSeconds >= 1
          ? node.data.timeoutSeconds
          : null;
      const agentAllowedTools =
        node.data.allowedTools && node.data.allowedTools.length > 0
          ? node.data.allowedTools
          : null;
      const agentConfig =
        trimmedTemplate || agentRetries !== null || agentTimeout !== null || agentAllowedTools
          ? {
              ...(trimmedTemplate ? { prompt_template: trimmedTemplate } : {}),
              ...(agentRetries !== null ? { max_retries: agentRetries } : {}),
              ...(agentTimeout !== null ? { timeout_seconds: agentTimeout } : {}),
              ...(agentAllowedTools ? { allowed_tools: agentAllowedTools } : {}),
            }
          : null;
      return {
        key: node.data.key.trim(),
        type: "agent" as const,
        agent_id: node.data.agentId ?? null,
        config: agentConfig,
      };
    });

  return { nodes: backendNodes, edges: compiledEdges, errors };
}
