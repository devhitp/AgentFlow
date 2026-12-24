import type { Edge, Node } from "@xyflow/react";

import type { ConditionOperator, WorkflowEdge, WorkflowExecutionStatus, WorkflowStep } from "@/types/workflow";

export type EditorNodeType = "start" | "agent" | "condition" | "end";
export type VisualExecutionStatus = "idle" | "running" | "succeeded" | "failed";

export interface EditorNodeData extends Record<string, unknown> {
  nodeType: EditorNodeType;
  key: string;
  label: string;
  description?: string;
  agentId?: string | null;
  agentName?: string | null;
  agentProvider?: string | null;
  agentModel?: string | null;
  agentIsActive?: boolean | null;
  promptTemplate?: string;
  // Visual condition-node defaults applied to outgoing branches when compiling to backend edges.
  conditionField?: string;
  conditionOperator?: ConditionOperator;
  conditionValue?: string;
  executionStatus?: VisualExecutionStatus;
  executionDurationMs?: number | null;
  executionStep?: WorkflowStep | null;
  hasValidationError?: boolean;
}

export interface EditorEdgeData extends Record<string, unknown> {
  field?: string;
  operator?: ConditionOperator;
  value?: string | null;
  isDefault?: boolean;
  priority: number;
  hasCondition?: boolean;
  label?: string;
  hasValidationError?: boolean;
  isActivePath?: boolean;
}

export type EditorNode = Node<EditorNodeData, EditorNodeType>;
export type EditorEdge = Edge<EditorEdgeData>;

export interface ValidationIssue {
  id: string;
  severity: "error" | "warning";
  message: string;
  nodeId?: string;
  edgeId?: string;
}

export interface EditorSnapshot {
  nodes: EditorNode[];
  edges: EditorEdge[];
}

export interface FlowCompilationResult {
  nodes: {
    key: string;
    type: "start" | "agent" | "end";
    agent_id: string | null;
    config: { prompt_template: string | null } | null;
  }[];
  edges: WorkflowEdge[];
  errors: ValidationIssue[];
}

export interface NodeExecutionState {
  status: VisualExecutionStatus;
  durationMs: number | null;
  step: WorkflowStep | null;
}

export const TERMINAL_EXECUTION_STATUSES: ReadonlySet<WorkflowExecutionStatus> = new Set([
  "succeeded",
  "failed",
  "cancelled",
]);

export const CONDITION_OPERATORS: readonly ConditionOperator[] = [
  "equals",
  "not_equals",
  "contains",
  "not_empty",
];
