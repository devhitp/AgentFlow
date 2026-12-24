import type { AgentProvider } from "@/types/agent";

export interface ProviderOption {
  id: AgentProvider;
  label: string;
  defaultModel: string;
  suggestedModels: readonly string[];
  description: string;
}

export const PROVIDER_OPTIONS: readonly ProviderOption[] = [
  {
    id: "ollama",
    label: "Ollama",
    defaultModel: "llama3.2",
    suggestedModels: ["llama3.2", "qwen2.5-coder", "mistral", "deepseek-r1"],
    description: "Local LLM runtime (no API keys required; inference arrives in Sprint 3).",
  },
] as const;

export const AGENT_LIMITS = {
  maxNameLength: 120,
  maxDescriptionLength: 2000,
  maxSystemPromptLength: 16000,
  maxModelNameLength: 120,
  minTemperature: 0,
  maxTemperature: 2,
  minMaxTokens: 1,
  maxMaxTokens: 32768,
} as const;
