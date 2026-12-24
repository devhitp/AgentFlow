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
export type ToolCallStatus = "succeeded" | "failed";

export interface ToolCallRecord {
  id: string;
  round_number: number;
  sequence_number: number;
  tool_name: string;
  arguments: Record<string, unknown> | unknown[] | string | null;
  status: ToolCallStatus;
  output: Record<string, unknown> | unknown[] | string | null;
  error_code: string | null;
  error_message: string | null;
  duration_ms: number | null;
  created_at: string;
}

export interface RetrievalSource {
  chunk_id: string;
  document_id: string;
  knowledge_base_id: string;
  source_filename: string;
  page_number: number | null;
  chunk_index: number;
  excerpt: string;
  similarity_score: number;
}

export interface RetrievalMetadata {
  knowledge_bases_searched: string[];
  retrieved_chunk_ids: string[];
  retrieved_document_ids: string[];
  embedding_model: string | null;
  retrieval_duration_ms: number | null;
  memory_count: number;
  memory_ids: string[];
  sources: RetrievalSource[];
}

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
  tool_calls: ToolCallRecord[];
  tool_call_count: number;
  total_tool_duration_ms: number;
  retrieval?: RetrievalMetadata | null;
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
  tool_calls: ToolCallRecord[];
  tool_call_count: number;
  total_tool_duration_ms: number;
  retrieval?: RetrievalMetadata | null;
  created_at: string;
  completed_at: string | null;
}

export interface ExecutionListResponse {
  items: ExecutionRecord[];
  total: number;
  limit: number;
  offset: number;
}
