import type { Agent } from "@/types/agent";

import { flowToWorkflow } from "./mapper.ts";
import { CONDITION_OPERATORS, type EditorEdge, type EditorNode, type ValidationIssue } from "./types.ts";

const KEY_PATTERN = /^[a-zA-Z0-9_-]+$/;
const TEMPLATE_VAR_PATTERN = /\{\{\s*([^{}]+?)\s*\}\}/g;
const STEP_REF_PATTERN = /^steps\.([a-zA-Z0-9_-]+)\.output$/;

const MAX_NODES = 20;
const MAX_EDGES = 40;

function extractTemplateRefs(template: string): { refs: string[]; malformed: boolean } {
  const stripped = template.replace(TEMPLATE_VAR_PATTERN, "");
  if (stripped.includes("{{") || stripped.includes("}}")) {
    return { refs: [], malformed: true };
  }
  const refs: string[] = [];
  TEMPLATE_VAR_PATTERN.lastIndex = 0;
  let match: RegExpExecArray | null = TEMPLATE_VAR_PATTERN.exec(template);
  while (match !== null) {
    refs.push(match[1].trim());
    match = TEMPLATE_VAR_PATTERN.exec(template);
  }
  return { refs, malformed: false };
}

function computeAncestors(
  nodeKeys: string[],
  reverseAdj: Map<string, string[]>
): Map<string, Set<string>> {
  const ancestors = new Map<string, Set<string>>();
  for (const key of nodeKeys) {
    const seen = new Set<string>();
    const queue = [...(reverseAdj.get(key) ?? [])];
    while (queue.length > 0) {
      const parent = queue.shift()!;
      if (seen.has(parent)) continue;
      seen.add(parent);
      queue.push(...(reverseAdj.get(parent) ?? []));
    }
    ancestors.set(key, seen);
  }
  return ancestors;
}

/**
 * Client-side pre-validation mirroring backend WorkflowValidationService invariants.
 * Backend validation remains the final authority on save and execution.
 */
export function validateWorkflowGraph(
  editorNodes: readonly EditorNode[],
  editorEdges: readonly EditorEdge[],
  ownedAgents: readonly Agent[] = []
): ValidationIssue[] {
  const compiled = flowToWorkflow(editorNodes, editorEdges);
  const issues: ValidationIssue[] = [...compiled.errors];
  const nodeIdByKey = new Map(editorNodes.map((n) => [n.data.key.trim(), n.id]));
  const agentById = new Map(ownedAgents.map((a) => [a.id, a]));

  if (compiled.nodes.length > MAX_NODES) {
    issues.push({
      id: "max-nodes",
      severity: "error",
      message: `Workflow exceeds maximum allowed nodes (${MAX_NODES}).`,
    });
  }
  if (compiled.edges.length > MAX_EDGES) {
    issues.push({
      id: "max-edges",
      severity: "error",
      message: `Workflow exceeds maximum allowed edges (${MAX_EDGES}).`,
    });
  }

  const nodeMap = new Map<string, (typeof compiled.nodes)[number]>();
  const startKeys: string[] = [];
  const endKeys: string[] = [];

  for (const node of compiled.nodes) {
    if (!node.key || !KEY_PATTERN.test(node.key)) {
      issues.push({
        id: `invalid-key-${node.key}`,
        severity: "error",
        message: `Node key '${node.key || "(empty)"}' must use letters, numbers, '_' or '-'.`,
        nodeId: nodeIdByKey.get(node.key),
      });
    }
    if (nodeMap.has(node.key)) {
      issues.push({
        id: `dup-key-${node.key}`,
        severity: "error",
        message: `Duplicate node key '${node.key}'.`,
        nodeId: nodeIdByKey.get(node.key),
      });
      continue;
    }
    nodeMap.set(node.key, node);

    if (node.type === "start") {
      startKeys.push(node.key);
    } else if (node.type === "end") {
      endKeys.push(node.key);
    } else if (node.type === "agent" || node.type === "supervisor") {
      if (!node.agent_id) {
        issues.push({
          id: `missing-agent-${node.key}`,
          severity: "error",
          message: `${node.type === "supervisor" ? "Supervisor" : "Agent"} node '${node.key}' requires an owned active agent.`,
          nodeId: nodeIdByKey.get(node.key),
        });
      } else if (ownedAgents.length > 0) {
        const agent = agentById.get(node.agent_id);
        if (!agent) {
          issues.push({
            id: `unknown-agent-${node.key}`,
            severity: "error",
            message: `Node '${node.key}' references an agent you do not own.`,
            nodeId: nodeIdByKey.get(node.key),
          });
        } else if (!agent.is_active) {
          issues.push({
            id: `inactive-agent-${node.key}`,
            severity: "error",
            message: `Agent '${agent.name}' on node '${node.key}' is inactive.`,
            nodeId: nodeIdByKey.get(node.key),
          });
        }
      }
      if (
        node.type === "supervisor" &&
        (!node.config?.delegate_agent_ids || node.config.delegate_agent_ids.length === 0)
      ) {
        issues.push({
          id: `missing-delegates-${node.key}`,
          severity: "error",
          message: `Supervisor node '${node.key}' requires at least one delegate worker agent.`,
          nodeId: nodeIdByKey.get(node.key),
        });
      }
    }
  }

  if (startKeys.length !== 1) {
    issues.push({
      id: "start-count",
      severity: "error",
      message: `Workflow must contain exactly one 'start' node (found ${startKeys.length}).`,
    });
  }
  if (endKeys.length < 1) {
    issues.push({
      id: "end-count",
      severity: "error",
      message: "Workflow must contain at least one 'end' node.",
    });
  }

  const forwardAdj = new Map<string, string[]>();
  const reverseAdj = new Map<string, string[]>();
  const outgoing = new Map<string, typeof compiled.edges>();
  const seenPairs = new Set<string>();

  for (const key of nodeMap.keys()) {
    forwardAdj.set(key, []);
    reverseAdj.set(key, []);
    outgoing.set(key, []);
  }

  for (const edge of compiled.edges) {
    if (!nodeMap.has(edge.source) || !nodeMap.has(edge.target)) {
      issues.push({
        id: `edge-ref-${edge.source}-${edge.target}`,
        severity: "error",
        message: `Edge '${edge.source} → ${edge.target}' references an unknown node.`,
      });
      continue;
    }
    if (edge.source === edge.target) {
      issues.push({
        id: `self-loop-${edge.source}`,
        severity: "error",
        message: `Self-loop is not allowed on node '${edge.source}'.`,
        nodeId: nodeIdByKey.get(edge.source),
      });
      continue;
    }
    const pairKey = `${edge.source}->${edge.target}`;
    if (seenPairs.has(pairKey)) {
      issues.push({
        id: `dup-edge-${pairKey}`,
        severity: "error",
        message: `Duplicate edge from '${edge.source}' to '${edge.target}'.`,
        nodeId: nodeIdByKey.get(edge.source),
      });
      continue;
    }
    seenPairs.add(pairKey);
    forwardAdj.get(edge.source)!.push(edge.target);
    reverseAdj.get(edge.target)!.push(edge.source);
    outgoing.get(edge.source)!.push(edge);
  }

  if (startKeys.length === 1) {
    const startKey = startKeys[0];
    if ((reverseAdj.get(startKey)?.length ?? 0) > 0) {
      issues.push({
        id: "start-incoming",
        severity: "error",
        message: "Start node cannot have incoming edges.",
        nodeId: nodeIdByKey.get(startKey),
      });
    }
    if ((forwardAdj.get(startKey)?.length ?? 0) === 0) {
      issues.push({
        id: "start-outgoing",
        severity: "error",
        message: "Start node must connect to at least one outgoing node.",
        nodeId: nodeIdByKey.get(startKey),
      });
    }
  }

  for (const endKey of endKeys) {
    if ((forwardAdj.get(endKey)?.length ?? 0) > 0) {
      issues.push({
        id: `end-outgoing-${endKey}`,
        severity: "error",
        message: `End node '${endKey}' cannot have outgoing edges.`,
        nodeId: nodeIdByKey.get(endKey),
      });
    }
    if ((reverseAdj.get(endKey)?.length ?? 0) === 0) {
      issues.push({
        id: `end-incoming-${endKey}`,
        severity: "error",
        message: `End node '${endKey}' must have at least one incoming edge.`,
        nodeId: nodeIdByKey.get(endKey),
      });
    }
  }

  // Kahn's topological sort for cycle detection.
  const inDegree = new Map<string, number>();
  for (const key of nodeMap.keys()) {
    inDegree.set(key, reverseAdj.get(key)?.length ?? 0);
  }
  const topoQueue = [...nodeMap.keys()].filter((k) => (inDegree.get(k) ?? 0) === 0);
  let visited = 0;
  while (topoQueue.length > 0) {
    const curr = topoQueue.shift()!;
    visited += 1;
    for (const nxt of forwardAdj.get(curr) ?? []) {
      const deg = (inDegree.get(nxt) ?? 1) - 1;
      inDegree.set(nxt, deg);
      if (deg === 0) topoQueue.push(nxt);
    }
  }
  if (visited !== nodeMap.size && nodeMap.size > 0) {
    issues.push({
      id: "cycle-detected",
      severity: "error",
      message: "Workflow contains a cycle; only directed acyclic graphs (DAGs) are supported.",
    });
  }

  // Forward reachability from start.
  if (startKeys.length === 1) {
    const reachable = new Set<string>();
    const queue = [startKeys[0]];
    while (queue.length > 0) {
      const curr = queue.shift()!;
      if (reachable.has(curr)) continue;
      reachable.add(curr);
      queue.push(...(forwardAdj.get(curr) ?? []));
    }
    const unreachable = [...nodeMap.keys()].filter((k) => !reachable.has(k));
    for (const key of unreachable) {
      issues.push({
        id: `unreachable-${key}`,
        severity: "error",
        message: `Node '${key}' is disconnected or unreachable from start.`,
        nodeId: nodeIdByKey.get(key),
      });
    }
  }

  // Backward reachability to end.
  if (endKeys.length > 0) {
    const canReachEnd = new Set<string>();
    const queue = [...endKeys];
    while (queue.length > 0) {
      const curr = queue.shift()!;
      if (canReachEnd.has(curr)) continue;
      canReachEnd.add(curr);
      queue.push(...(reverseAdj.get(curr) ?? []));
    }
    const deadEnds = [...nodeMap.keys()].filter((k) => !canReachEnd.has(k));
    for (const key of deadEnds) {
      issues.push({
        id: `dead-end-${key}`,
        severity: "error",
        message: `Node '${key}' has no valid path to an end node.`,
        nodeId: nodeIdByKey.get(key),
      });
    }
  }

  const ancestors = computeAncestors([...nodeMap.keys()], reverseAdj);

  // Validate conditional routing rules, priorities, and parallel fan-out.
  for (const [sourceKey, outEdges] of outgoing.entries()) {
    if (outEdges.length > 1) {
      const isParallelFanout = outEdges.every(
        (e) => !e.condition && !e.is_default
      );
      if (isParallelFanout) {
        continue;
      }
      const defaults = outEdges.filter(
        (e) => e.is_default || e.condition?.is_default || !e.condition
      );
      if (defaults.length > 1) {
        issues.push({
          id: `ambiguous-default-${sourceKey}`,
          severity: "error",
          message: `Ambiguous routing on '${sourceKey}': multiple default or unconditional outgoing edges.`,
          nodeId: nodeIdByKey.get(sourceKey),
        });
      } else if (defaults.length === 0) {
        issues.push({
          id: `missing-default-${sourceKey}`,
          severity: "warning",
          message: `Branching node '${sourceKey}' has no default fallback edge; execution will fail if no condition matches.`,
          nodeId: nodeIdByKey.get(sourceKey),
        });
      }
    }

    const seenPriorities = new Set<number>();
    for (const edge of outEdges) {
      const isDefault = Boolean(edge.is_default || edge.condition?.is_default);
      if (!edge.condition || isDefault) continue;
      if (!CONDITION_OPERATORS.includes(edge.condition.operator)) {
        issues.push({
          id: `bad-op-${edge.source}-${edge.target}`,
          severity: "error",
          message: `Unsupported condition operator '${edge.condition.operator}' on '${edge.source} → ${edge.target}'.`,
          nodeId: nodeIdByKey.get(edge.source),
        });
      }
      if (edge.condition.operator !== "not_empty" && !edge.condition.value) {
        issues.push({
          id: `missing-val-${edge.source}-${edge.target}`,
          severity: "error",
          message: `Condition on '${edge.source} → ${edge.target}' with '${edge.condition.operator}' requires a value.`,
          nodeId: nodeIdByKey.get(edge.source),
        });
      }
      if (outEdges.length > 1) {
        if (seenPriorities.has(edge.priority)) {
          issues.push({
            id: `dup-priority-${sourceKey}-${edge.priority}`,
            severity: "error",
            message: `Duplicate priority ${edge.priority} on conditional edges from '${sourceKey}'.`,
            nodeId: nodeIdByKey.get(sourceKey),
          });
        }
        seenPriorities.add(edge.priority);
      }

      const field = edge.condition.field.trim();
      if (field !== "input.message" && field !== "last_output") {
        const match = STEP_REF_PATTERN.exec(field);
        if (!match) {
          issues.push({
            id: `bad-field-${edge.source}-${edge.target}`,
            severity: "error",
            message: `Invalid condition field '${field}' on '${edge.source} → ${edge.target}'.`,
            nodeId: nodeIdByKey.get(sourceKey),
          });
        } else {
          const refKey = match[1];
          const targetNode = nodeMap.get(refKey);
          if (!targetNode || (targetNode.type !== "agent" && targetNode.type !== "approval")) {
            issues.push({
              id: `unknown-cond-node-${sourceKey}-${refKey}`,
              severity: "error",
              message: `Condition on '${sourceKey}' references unknown node '${refKey}'.`,
              nodeId: nodeIdByKey.get(sourceKey),
            });
          } else if (refKey !== sourceKey && !ancestors.get(sourceKey)?.has(refKey)) {
            issues.push({
              id: `future-cond-node-${sourceKey}-${refKey}`,
              severity: "error",
              message: `Condition on '${sourceKey}' references non-upstream node '${refKey}'.`,
              nodeId: nodeIdByKey.get(sourceKey),
            });
          }
        }
      }
    }
  }

  // Validate prompt templates on agent nodes and context templates on approval nodes.
  for (const node of compiled.nodes) {
    const template =
      node.type === "agent"
        ? node.config?.prompt_template
        : node.type === "approval"
          ? node.config?.context_template
          : null;
    if (!template) continue;
    const { refs, malformed } = extractTemplateRefs(template);
    if (malformed) {
      issues.push({
        id: `malformed-tpl-${node.key}`,
        severity: "error",
        message: `Malformed template brace syntax on node '${node.key}'.`,
        nodeId: nodeIdByKey.get(node.key),
      });
      continue;
    }
    for (const ref of refs) {
      if (ref === "input.message") continue;
      const match = STEP_REF_PATTERN.exec(ref);
      if (!match) {
        issues.push({
          id: `unsupported-tpl-${node.key}-${ref}`,
          severity: "error",
          message: `Unsupported template reference '${ref}' on '${node.key}'. Allowed: {{input.message}} or {{steps.<node_key>.output}}.`,
          nodeId: nodeIdByKey.get(node.key),
        });
        continue;
      }
      const refKey = match[1];
      const refNode = nodeMap.get(refKey);
      if (!refNode || (refNode.type !== "agent" && refNode.type !== "approval")) {
        issues.push({
          id: `unknown-tpl-node-${node.key}-${refKey}`,
          severity: "error",
          message: `Template on '${node.key}' references unknown node '${refKey}'.`,
          nodeId: nodeIdByKey.get(node.key),
        });
      } else if (!ancestors.get(node.key)?.has(refKey)) {
        issues.push({
          id: `future-tpl-node-${node.key}-${refKey}`,
          severity: "error",
          message: `Template on '${node.key}' references non-ancestor node '${refKey}'.`,
          nodeId: nodeIdByKey.get(node.key),
        });
      }
    }
  }

  return issues;
}
