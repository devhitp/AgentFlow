import type {
  Agent,
  AgentCreateInput,
  AgentListResponse,
  AgentUpdateInput,
  ApiErrorEnvelope,
  UserProfile,
} from "@/types/agent";
import type {
  AgentRunResult,
  ExecutionListResponse,
  ExecutionRecord,
  InstalledModelsResponse,
  ProviderStatus,
} from "@/types/execution";
import type {
  AgentToolsResponse,
  ToolBindingUpdate,
  ToolListResponse,
} from "@/types/tool";
import type {
  Workflow,
  WorkflowCreateInput,
  WorkflowExecution,
  WorkflowExecutionListResponse,
  WorkflowListResponse,
  WorkflowStep,
  WorkflowUpdateInput,
} from "@/types/workflow";

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(path, {
    ...init,
    headers,
    credentials: "same-origin",
    cache: "no-store",
  });

  if (response.status === 204) {
    return undefined as T;
  }

  let data: unknown = null;
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    data = await response.json();
  }

  if (!response.ok) {
    const envelope = (data ?? {}) as ApiErrorEnvelope;
    throw new ApiClientError(
      response.status,
      envelope.error?.code ?? `http_${response.status}`,
      envelope.error?.message ?? "Request failed",
      envelope.error?.details
    );
  }

  return data as T;
}

export const authApi = {
  register(payload: { email: string; password: string }): Promise<UserProfile> {
    return apiRequest<UserProfile>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  login(payload: {
    email: string;
    password: string;
  }): Promise<{ authenticated: boolean; expires_in: number }> {
    return apiRequest<{ authenticated: boolean; expires_in: number }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  logout(): Promise<{ authenticated: boolean }> {
    return apiRequest<{ authenticated: boolean }>("/api/auth/logout", {
      method: "POST",
    });
  },

  me(): Promise<UserProfile> {
    return apiRequest<UserProfile>("/api/auth/me", { method: "GET" });
  },
};

export const agentsApi = {
  list(params: { limit?: number; offset?: number } = {}): Promise<AgentListResponse> {
    const search = new URLSearchParams();
    if (params.limit !== undefined) search.set("limit", String(params.limit));
    if (params.offset !== undefined) search.set("offset", String(params.offset));
    const query = search.toString();
    return apiRequest<AgentListResponse>(`/api/agents${query ? `?${query}` : ""}`, {
      method: "GET",
    });
  },

  get(agentId: string): Promise<Agent> {
    return apiRequest<Agent>(`/api/agents/${encodeURIComponent(agentId)}`, {
      method: "GET",
    });
  },

  create(payload: AgentCreateInput): Promise<Agent> {
    return apiRequest<Agent>("/api/agents", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  update(agentId: string, payload: AgentUpdateInput): Promise<Agent> {
    return apiRequest<Agent>(`/api/agents/${encodeURIComponent(agentId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  delete(agentId: string): Promise<void> {
    return apiRequest<void>(`/api/agents/${encodeURIComponent(agentId)}`, {
      method: "DELETE",
    });
  },
};

export const toolsApi = {
  list(): Promise<ToolListResponse> {
    return apiRequest<ToolListResponse>("/api/tools", { method: "GET" });
  },

  getAgentTools(agentId: string): Promise<AgentToolsResponse> {
    return apiRequest<AgentToolsResponse>(`/api/agents/${encodeURIComponent(agentId)}/tools`, {
      method: "GET",
    });
  },

  updateAgentTools(agentId: string, bindings: ToolBindingUpdate[]): Promise<AgentToolsResponse> {
    return apiRequest<AgentToolsResponse>(`/api/agents/${encodeURIComponent(agentId)}/tools`, {
      method: "PUT",
      body: JSON.stringify({ bindings }),
    });
  },
};

export const providersApi = {
  ollamaStatus(): Promise<ProviderStatus> {
    return apiRequest<ProviderStatus>("/api/providers/ollama/status", {
      method: "GET",
    });
  },

  ollamaModels(): Promise<InstalledModelsResponse> {
    return apiRequest<InstalledModelsResponse>("/api/providers/ollama/models", {
      method: "GET",
    });
  },
};

export const executionsApi = {
  runAgent(agentId: string, message: string): Promise<AgentRunResult> {
    return apiRequest<AgentRunResult>(`/api/agents/${encodeURIComponent(agentId)}/run`, {
      method: "POST",
      body: JSON.stringify({ message }),
    });
  },

  listByAgent(
    agentId: string,
    params: { limit?: number; offset?: number } = {}
  ): Promise<ExecutionListResponse> {
    const search = new URLSearchParams();
    if (params.limit !== undefined) search.set("limit", String(params.limit));
    if (params.offset !== undefined) search.set("offset", String(params.offset));
    const query = search.toString();
    return apiRequest<ExecutionListResponse>(
      `/api/agents/${encodeURIComponent(agentId)}/executions${query ? `?${query}` : ""}`,
      { method: "GET" }
    );
  },

  get(executionId: string): Promise<ExecutionRecord> {
    return apiRequest<ExecutionRecord>(`/api/executions/${encodeURIComponent(executionId)}`, {
      method: "GET",
    });
  },
};

export const workflowsApi = {
  list(params: { limit?: number; offset?: number } = {}): Promise<WorkflowListResponse> {
    const search = new URLSearchParams();
    if (params.limit !== undefined) search.set("limit", String(params.limit));
    if (params.offset !== undefined) search.set("offset", String(params.offset));
    const query = search.toString();
    return apiRequest<WorkflowListResponse>(`/api/workflows${query ? `?${query}` : ""}`, {
      method: "GET",
    });
  },

  get(workflowId: string): Promise<Workflow> {
    return apiRequest<Workflow>(`/api/workflows/${encodeURIComponent(workflowId)}`, {
      method: "GET",
    });
  },

  create(payload: WorkflowCreateInput): Promise<Workflow> {
    return apiRequest<Workflow>("/api/workflows", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  update(workflowId: string, payload: WorkflowUpdateInput): Promise<Workflow> {
    return apiRequest<Workflow>(`/api/workflows/${encodeURIComponent(workflowId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  delete(workflowId: string): Promise<void> {
    return apiRequest<void>(`/api/workflows/${encodeURIComponent(workflowId)}`, {
      method: "DELETE",
    });
  },

  run(workflowId: string, message: string): Promise<WorkflowExecution> {
    return apiRequest<WorkflowExecution>(
      `/api/workflows/${encodeURIComponent(workflowId)}/run`,
      {
        method: "POST",
        body: JSON.stringify({ message }),
      }
    );
  },

  listExecutions(
    workflowId: string,
    params: { limit?: number; offset?: number } = {}
  ): Promise<WorkflowExecutionListResponse> {
    const search = new URLSearchParams();
    if (params.limit !== undefined) search.set("limit", String(params.limit));
    if (params.offset !== undefined) search.set("offset", String(params.offset));
    const query = search.toString();
    return apiRequest<WorkflowExecutionListResponse>(
      `/api/workflows/${encodeURIComponent(workflowId)}/executions${query ? `?${query}` : ""}`,
      { method: "GET" }
    );
  },

  getExecution(executionId: string): Promise<WorkflowExecution> {
    return apiRequest<WorkflowExecution>(
      `/api/workflow-executions/${encodeURIComponent(executionId)}`,
      { method: "GET" }
    );
  },

  getExecutionSteps(executionId: string): Promise<WorkflowStep[]> {
    return apiRequest<WorkflowStep[]>(
      `/api/workflow-executions/${encodeURIComponent(executionId)}/steps`,
      { method: "GET" }
    );
  },
};
