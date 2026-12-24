export type AgentProvider = "ollama";

export interface UserProfile {
  id: string;
  email: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface Agent {
  id: string;
  owner_id: string;
  name: string;
  description: string | null;
  system_prompt: string;
  provider: AgentProvider;
  model_name: string;
  temperature: number;
  max_tokens: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface AgentListResponse {
  items: Agent[];
  total: number;
  limit: number;
  offset: number;
}

export interface AgentCreateInput {
  name: string;
  description: string | null;
  system_prompt: string;
  provider: AgentProvider;
  model_name: string;
  temperature: number;
  max_tokens: number;
  is_active: boolean;
}

export type AgentUpdateInput = Partial<AgentCreateInput>;

export interface ApiErrorEnvelope {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
}
