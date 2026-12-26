export type IngestionStatus = "pending" | "processing" | "completed" | "failed";
export type MemoryType = "preference" | "project_context" | "instruction" | "fact" | "other";

export interface EmbeddingStatus {
  provider: string;
  status: "connected" | "disconnected";
  model: string;
  dimensions: number;
  model_available: boolean;
  version: string | null;
}

export interface EmbeddingModelsResponse {
  provider: string;
  configured_model: string;
  dimensions: number;
  models: string[];
}

export interface KnowledgeBase {
  id: string;
  owner_id: string;
  name: string;
  description: string | null;
  document_count: number;
  completed_documents: number;
  failed_documents: number;
  processing_documents: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeBaseListResponse {
  items: KnowledgeBase[];
  total: number;
  limit: number;
  offset: number;
}

export interface KnowledgeDocument {
  id: string;
  knowledge_base_id: string;
  owner_id: string;
  display_filename: string;
  mime_type: string;
  file_size_bytes: number;
  checksum_sha256: string;
  status: IngestionStatus;
  metadata_json: Record<string, unknown> | null;
  chunk_count: number;
  embedding_model: string | null;
  embedding_dimensions: number | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface DocumentListResponse {
  items: KnowledgeDocument[];
  total: number;
  limit: number;
  offset: number;
}

export interface RetrievedChunk {
  chunk_id: string;
  document_id: string;
  knowledge_base_id: string;
  source_filename: string;
  page_number: number | null;
  chunk_index: number;
  text: string;
  similarity_score: number;
}

export interface KnowledgeSearchResponse {
  knowledge_base_id: string;
  embedding_model: string;
  embedding_dimensions: number;
  results: RetrievedChunk[];
  duration_ms: number;
  mode_requested?: "semantic" | "keyword" | "hybrid";
  mode_used?: "semantic" | "keyword" | "hybrid";
  reranked?: boolean;
  insufficient_evidence?: boolean;
  diagnostics?: Record<string, unknown>;
}

export interface AgentKnowledgeBinding {
  knowledge_base_id: string;
  name: string;
  description: string | null;
  document_count: number;
  enabled: boolean;
  updated_at: string | null;
}

export interface AgentKnowledgeBindingsResponse {
  agent_id: string;
  items: AgentKnowledgeBinding[];
}

export interface AgentMemory {
  id: string;
  owner_id: string;
  agent_id: string;
  memory_type: MemoryType;
  content: string;
  metadata_json: Record<string, unknown> | null;
  embedding_model: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface MemoryListResponse {
  items: AgentMemory[];
  total: number;
  limit: number;
  offset: number;
}
