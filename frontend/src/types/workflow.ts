export type WorkflowNodeType = "start" | "agent" | "approval" | "supervisor" | "end";
export type DelegationStrategy = "auto" | "round_robin";
export type ConditionOperator = "equals" | "not_equals" | "contains" | "not_empty";
export type WorkflowExecutionStatus =
  | "pending"
  | "queued"
  | "running"
  | "awaiting_approval"
  | "cancel_requested"
  | "succeeded"
  | "failed"
  | "cancelled";

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired" | "cancelled";

export interface EdgeCondition {
  field: string;
  operator: ConditionOperator;
  value?: string | null;
  is_default?: boolean;
}

export interface WorkflowNodeConfig {
  prompt_template?: string | null;
  max_retries?: number | null;
  allowed_tools?: string[] | null;
  delegate_agent_ids?: string[] | null;
  max_delegations?: number | null;
  delegation_strategy?: DelegationStrategy | null;
  display_name?: string | null;
  description?: string | null;
  instructions?: string | null;
  context_template?: string | null;
  timeout_seconds?: number | null;
}

export interface ApprovalRequest {
  id: string;
  workflow_execution_id: string;
  workflow_id: string;
  workflow_name?: string | null;
  owner_id: string;
  node_key: string;
  display_name: string;
  instructions: string;
  context_json: Record<string, unknown> | null;
  status: ApprovalStatus;
  decision: string | null;
  decision_comment: string | null;
  reviewer_id: string | null;
  decided_at: string | null;
  expires_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApprovalListResponse {
  items: ApprovalRequest[];
  total: number;
  limit: number;
  offset: number;
}

export interface WorkflowNode {
  key: string;
  type: WorkflowNodeType;
  agent_id?: string | null;
  config?: WorkflowNodeConfig | null;
}

export interface WorkflowEdge {
  source: string;
  target: string;
  condition?: EdgeCondition | null;
  is_default?: boolean;
  priority: number;
}

export interface WorkflowCreateInput {
  name: string;
  description?: string | null;
  is_active: boolean;
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
}

export interface WorkflowUpdateInput {
  name?: string;
  description?: string | null;
  is_active?: boolean;
  nodes?: WorkflowNode[];
  edges?: WorkflowEdge[];
}

export interface Workflow {
  id: string;
  owner_id: string;
  name: string;
  description: string | null;
  is_active: boolean;
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  agent_node_count: number;
  created_at: string;
  updated_at: string;
}

export interface WorkflowListItem {
  id: string;
  owner_id: string;
  name: string;
  description: string | null;
  is_active: boolean;
  agent_node_count: number;
  last_execution_status: WorkflowExecutionStatus | null;
  created_at: string;
  updated_at: string;
}

export interface WorkflowListResponse {
  items: WorkflowListItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface WorkflowStep {
  id: string;
  workflow_execution_id: string;
  node_key: string;
  agent_id: string | null;
  agent_name: string | null;
  agent_execution_id: string | null;
  parent_step_id?: string | null;
  sequence_number: number;
  status: string;
  input_json: Record<string, unknown> | null;
  output_json: Record<string, unknown> | null;
  task_metadata_json?: Record<string, unknown> | null;
  duration_ms: number | null;
  error_code: string | null;
  error_message: string | null;
  started_at: string;
  completed_at: string | null;
}

export interface WorkflowExecution {
  id: string;
  workflow_id: string;
  owner_id: string;
  status: WorkflowExecutionStatus;
  checkpoint_thread_id?: string | null;
  attempt_count?: number;
  max_attempts?: number;
  input_json: Record<string, unknown>;
  output_json: Record<string, unknown> | null;
  current_node_key: string | null;
  total_nodes: number;
  completed_nodes: number;
  error_code: string | null;
  error_message: string | null;
  duration_ms: number | null;
  cancel_requested_at?: string | null;
  paused_at?: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at?: string | null;
  pending_approval_id?: string | null;
  steps: WorkflowStep[];
  approvals?: ApprovalRequest[];
}

export interface WorkflowExecutionListResponse {
  items: WorkflowExecution[];
  total: number;
  limit: number;
  offset: number;
}
