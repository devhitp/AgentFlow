export type ToolPermission = "read_only";

export interface ToolDefinition {
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
  permission: ToolPermission;
  timeout_seconds: number;
}

export interface ToolListResponse {
  items: ToolDefinition[];
}

export interface AgentToolBinding extends ToolDefinition {
  enabled: boolean;
  updated_at: string | null;
}

export interface AgentToolsResponse {
  agent_id: string;
  items: AgentToolBinding[];
}

export interface ToolBindingUpdate {
  tool_name: string;
  enabled: boolean;
}
