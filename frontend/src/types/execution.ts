export type ProviderHealthState = "connected" | "disconnected";

export interface ProviderStatus {
  provider: string;
  status: ProviderHealthState;
  version: string | null;
}

export interface InstalledModel {
  name: string;
  tag: string | null;
  size_bytes: number | null;
  modified_at: string | null;
}

export interface InstalledModelsResponse {
  provider: string;
  models: InstalledModel[];
}

export type ExecutionStatus = "pending" | "running" | "succeeded" | "failed";

export interface AgentRunResult {
  execution_id: string;
  agent_id: string;
  status: ExecutionStatus;
  response: string | null;
  model_name: string;
  provider: string;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_duration_ms: number | null;
  created_at: string;
  completed_at: string | null;
}

export interface ExecutionRecord {
  id: string;
  agent_id: string;
  owner_id: string;
  input_message: string;
  output_message: string | null;
  model_name: string;
  provider: string;
  status: ExecutionStatus;
  error_code: string | null;
  error_message: string | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_duration_ms: number | null;
  created_at: string;
  completed_at: string | null;
}

export interface ExecutionListResponse {
  items: ExecutionRecord[];
  total: number;
  limit: number;
  offset: number;
}
