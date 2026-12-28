"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { AGENT_LIMITS, PROVIDER_OPTIONS } from "@/lib/providers";
import type { Agent, AgentCreateInput, AgentProvider } from "@/types/agent";

interface AgentFormProps {
  initialAgent?: Agent;
  submitLabel: string;
  onSubmit: (payload: AgentCreateInput) => Promise<void>;
  onCancel?: () => void;
  serverError?: string | null;
}

interface FieldErrors {
  name?: string;
  system_prompt?: string;
  model_name?: string;
  temperature?: string;
  max_tokens?: string;
}

export function AgentForm({
  initialAgent,
  submitLabel,
  onSubmit,
  onCancel,
  serverError,
}: AgentFormProps) {
  const defaultProvider = PROVIDER_OPTIONS[0];
  const [name, setName] = useState(initialAgent?.name ?? "");
  const [description, setDescription] = useState(initialAgent?.description ?? "");
  const [systemPrompt, setSystemPrompt] = useState(initialAgent?.system_prompt ?? "");
  const [provider, setProvider] = useState<AgentProvider>(
    initialAgent?.provider ?? defaultProvider.id
  );
  const [modelName, setModelName] = useState(
    initialAgent?.model_name ?? defaultProvider.defaultModel
  );
  const [temperature, setTemperature] = useState(String(initialAgent?.temperature ?? 0.7));
  const [maxTokens, setMaxTokens] = useState(String(initialAgent?.max_tokens ?? 2048));
  const [isActive, setIsActive] = useState(initialAgent?.is_active ?? true);
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});

  const activeProvider =
    PROVIDER_OPTIONS.find((item) => item.id === provider) ?? defaultProvider;

  function validate(): AgentCreateInput | null {
    const errors: FieldErrors = {};
    const trimmedName = name.trim();
    const trimmedPrompt = systemPrompt.trim();
    const trimmedModel = modelName.trim();
    const parsedTemp = Number(temperature);
    const parsedMaxTokens = Number(maxTokens);

    if (!trimmedName) {
      errors.name = "Agent name is required.";
    } else if (trimmedName.length > AGENT_LIMITS.maxNameLength) {
      errors.name = `Agent name cannot exceed ${AGENT_LIMITS.maxNameLength} characters.`;
    }

    if (!trimmedPrompt) {
      errors.system_prompt = "System prompt is required.";
    } else if (trimmedPrompt.length > AGENT_LIMITS.maxSystemPromptLength) {
      errors.system_prompt = `System prompt cannot exceed ${AGENT_LIMITS.maxSystemPromptLength} characters.`;
    }

    if (!trimmedModel) {
      errors.model_name = "Model identifier is required.";
    } else if (trimmedModel.length > AGENT_LIMITS.maxModelNameLength) {
      errors.model_name = `Model name cannot exceed ${AGENT_LIMITS.maxModelNameLength} characters.`;
    }

    if (
      temperature.trim() === "" ||
      Number.isNaN(parsedTemp) ||
      parsedTemp < AGENT_LIMITS.minTemperature ||
      parsedTemp > AGENT_LIMITS.maxTemperature
    ) {
      errors.temperature = `Temperature must be between ${AGENT_LIMITS.minTemperature} and ${AGENT_LIMITS.maxTemperature}.`;
    }

    if (
      maxTokens.trim() === "" ||
      !Number.isInteger(parsedMaxTokens) ||
      parsedMaxTokens < AGENT_LIMITS.minMaxTokens ||
      parsedMaxTokens > AGENT_LIMITS.maxMaxTokens
    ) {
      errors.max_tokens = `Max tokens must be an integer between ${AGENT_LIMITS.minMaxTokens} and ${AGENT_LIMITS.maxMaxTokens}.`;
    }

    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) {
      return null;
    }

    return {
      name: trimmedName,
      description: description.trim() || null,
      system_prompt: trimmedPrompt,
      provider,
      model_name: trimmedModel,
      temperature: parsedTemp,
      max_tokens: parsedMaxTokens,
      is_active: isActive,
    };
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload = validate();
    if (!payload) return;

    setSubmitting(true);
    try {
      await onSubmit(payload);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-6" noValidate>
      <Card>
        <CardHeader>
          <CardTitle>Identity & Prompt</CardTitle>
          <CardDescription>
            Define the agent&apos;s role and behavior instructions. Execution is available via
            the Playground and Workflow builder.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="agent-name">Name</Label>
            <Input
              id="agent-name"
              placeholder="Code Reviewer"
              value={name}
              onChange={(event) => setName(event.target.value)}
              disabled={submitting}
              maxLength={AGENT_LIMITS.maxNameLength}
              aria-invalid={Boolean(fieldErrors.name)}
            />
            {fieldErrors.name ? (
              <p className="text-xs text-red-600 dark:text-red-400">{fieldErrors.name}</p>
            ) : null}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="agent-description">Description (optional)</Label>
            <Input
              id="agent-description"
              placeholder="Reviews pull requests for correctness, clarity, and security issues."
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              disabled={submitting}
              maxLength={AGENT_LIMITS.maxDescriptionLength}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="agent-system-prompt">System Prompt</Label>
            <Textarea
              id="agent-system-prompt"
              className="min-h-[140px] font-mono text-xs leading-relaxed"
              placeholder="You are a careful senior software engineer..."
              value={systemPrompt}
              onChange={(event) => setSystemPrompt(event.target.value)}
              disabled={submitting}
              aria-invalid={Boolean(fieldErrors.system_prompt)}
            />
            {fieldErrors.system_prompt ? (
              <p className="text-xs text-red-600 dark:text-red-400">
                {fieldErrors.system_prompt}
              </p>
            ) : null}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Model Configuration</CardTitle>
          <CardDescription>{activeProvider.description}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="agent-provider">Provider</Label>
              <select
                id="agent-provider"
                value={provider}
                onChange={(event) => setProvider(event.target.value as AgentProvider)}
                disabled={submitting}
                className="flex h-9 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {PROVIDER_OPTIONS.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="agent-model-name">Model Identifier</Label>
              <Input
                id="agent-model-name"
                list="suggested-models"
                placeholder={activeProvider.defaultModel}
                value={modelName}
                onChange={(event) => setModelName(event.target.value)}
                disabled={submitting}
                aria-invalid={Boolean(fieldErrors.model_name)}
              />
              <datalist id="suggested-models">
                {activeProvider.suggestedModels.map((model) => (
                  <option key={model} value={model} />
                ))}
              </datalist>
              {fieldErrors.model_name ? (
                <p className="text-xs text-red-600 dark:text-red-400">
                  {fieldErrors.model_name}
                </p>
              ) : null}
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="agent-temperature">Temperature (0 – 2)</Label>
              <Input
                id="agent-temperature"
                type="number"
                step="0.1"
                min={AGENT_LIMITS.minTemperature}
                max={AGENT_LIMITS.maxTemperature}
                value={temperature}
                onChange={(event) => setTemperature(event.target.value)}
                disabled={submitting}
                aria-invalid={Boolean(fieldErrors.temperature)}
              />
              {fieldErrors.temperature ? (
                <p className="text-xs text-red-600 dark:text-red-400">
                  {fieldErrors.temperature}
                </p>
              ) : null}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="agent-max-tokens">Max Tokens (1 – 32768)</Label>
              <Input
                id="agent-max-tokens"
                type="number"
                step="1"
                min={AGENT_LIMITS.minMaxTokens}
                max={AGENT_LIMITS.maxMaxTokens}
                value={maxTokens}
                onChange={(event) => setMaxTokens(event.target.value)}
                disabled={submitting}
                aria-invalid={Boolean(fieldErrors.max_tokens)}
              />
              {fieldErrors.max_tokens ? (
                <p className="text-xs text-red-600 dark:text-red-400">
                  {fieldErrors.max_tokens}
                </p>
              ) : null}
            </div>
          </div>

          <label className="flex cursor-pointer items-center gap-2.5 pt-1 text-sm text-foreground">
            <input
              type="checkbox"
              checked={isActive}
              onChange={(event) => setIsActive(event.target.checked)}
              disabled={submitting}
              className="h-4 w-4 rounded border-border accent-zinc-900 dark:accent-zinc-100"
            />
            <span>Active configuration</span>
          </label>
        </CardContent>
      </Card>

      {serverError ? (
        <div
          role="alert"
          className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-700 dark:text-red-300"
        >
          {serverError}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-end gap-2">
        {onCancel ? (
          <Button type="button" variant="outline" onClick={onCancel} disabled={submitting}>
            Cancel
          </Button>
        ) : null}
        <Button type="submit" disabled={submitting}>
          {submitting ? "Saving…" : submitLabel}
        </Button>
      </div>
    </form>
  );
}
