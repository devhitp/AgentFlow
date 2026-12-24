"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  Bot,
  Brain,
  CheckCircle2,
  Loader2,
  RefreshCw,
  Send,
  Trash2,
  User,
  Wrench,
} from "lucide-react";

import { ExecutionHistoryPanel } from "@/components/agents/execution-history-panel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { ApiClientError, agentsApi, executionsApi, providersApi } from "@/lib/api-client";
import type { Agent } from "@/types/agent";
import type {
  InstalledModel,
  ProviderStatus,
  RetrievalMetadata,
  ToolCallRecord,
} from "@/types/execution";

interface PlaygroundMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  modelName?: string;
  promptTokens?: number | null;
  completionTokens?: number | null;
  totalDurationMs?: number | null;
  toolCalls?: ToolCallRecord[];
  totalToolDurationMs?: number;
  retrieval?: RetrievalMetadata | null;
}

function modelMatchesInstalled(requested: string, models: InstalledModel[]): boolean {
  const req = requested.trim().toLowerCase();
  return models.some((m) => {
    const inst = m.name.trim().toLowerCase();
    return inst === req || (!req.includes(":") && inst === `${req}:latest`);
  });
}

function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

function formatJson(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  return JSON.stringify(value, null, 2);
}

interface AgentPlaygroundClientProps {
  agentId: string;
}

export function AgentPlaygroundClient({ agentId }: AgentPlaygroundClientProps) {
  const router = useRouter();
  const [agent, setAgent] = useState<Agent | null>(null);
  const [loadingAgent, setLoadingAgent] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [providerStatus, setProviderStatus] = useState<ProviderStatus | null>(null);
  const [installedModels, setInstalledModels] = useState<InstalledModel[] | null>(null);
  const [checkingRuntime, setCheckingRuntime] = useState(true);

  const [messages, setMessages] = useState<PlaygroundMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [historyRefreshToken, setHistoryRefreshToken] = useState(0);

  const refreshRuntimeStatus = useCallback(async () => {
    setCheckingRuntime(true);
    try {
      const status = await providersApi.ollamaStatus();
      setProviderStatus(status);
      if (status.status === "connected") {
        const modelsRes = await providersApi.ollamaModels();
        setInstalledModels(modelsRes.models);
      } else {
        setInstalledModels([]);
      }
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setProviderStatus({ provider: "ollama", status: "disconnected", version: null });
      setInstalledModels([]);
    } finally {
      setCheckingRuntime(false);
    }
  }, [router]);

  useEffect(() => {
    let active = true;
    agentsApi
      .get(agentId)
      .then((data) => {
        if (active) setAgent(data);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setLoadError(error instanceof ApiClientError ? error.message : "Agent not found.");
      })
      .finally(() => {
        if (active) setLoadingAgent(false);
      });

    providersApi
      .ollamaStatus()
      .then(async (status) => {
        if (!active) return;
        setProviderStatus(status);
        if (status.status === "connected") {
          const modelsRes = await providersApi.ollamaModels();
          if (active) setInstalledModels(modelsRes.models);
        } else {
          setInstalledModels([]);
        }
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setProviderStatus({ provider: "ollama", status: "disconnected", version: null });
        setInstalledModels([]);
      })
      .finally(() => {
        if (active) setCheckingRuntime(false);
      });

    return () => {
      active = false;
    };
  }, [agentId, router]);

  async function handleSend(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = input.trim();
    if (!trimmed) {
      setRunError("Please enter a message before sending.");
      return;
    }

    setRunError(null);
    setSending(true);
    const userMessageId = `user-${Date.now()}`;
    setMessages((prev) => [...prev, { id: userMessageId, role: "user", content: trimmed }]);
    setInput("");

    try {
      const result = await executionsApi.runAgent(agentId, trimmed);
      setMessages((prev) => [
        ...prev,
        {
          id: result.execution_id,
          role: "assistant",
          content: result.response ?? "",
          modelName: result.model_name,
          promptTokens: result.prompt_tokens,
          completionTokens: result.completion_tokens,
          totalDurationMs: result.total_duration_ms,
          toolCalls: result.tool_calls,
          totalToolDurationMs: result.total_tool_duration_ms,
          retrieval: result.retrieval ?? null,
        },
      ]);
      setHistoryRefreshToken((n) => n + 1);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setRunError(error instanceof ApiClientError ? error.message : "Failed to execute agent.");
      setHistoryRefreshToken((n) => n + 1);
    } finally {
      setSending(false);
    }
  }

  if (loadingAgent) {
    return (
      <Card>
        <CardHeader className="space-y-2">
          <div className="h-5 w-48 animate-pulse rounded bg-muted" />
          <div className="h-3 w-72 animate-pulse rounded bg-muted" />
        </CardHeader>
        <CardContent>
          <div className="h-48 w-full animate-pulse rounded bg-muted" />
        </CardContent>
      </Card>
    );
  }

  if (loadError || !agent) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Playground unavailable</CardTitle>
          <CardDescription>{loadError ?? "This agent could not be loaded."}</CardDescription>
        </CardHeader>
        <CardContent>
          <Button asChild variant="outline" size="sm">
            <Link href="/agents">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Agents
            </Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  const isConnected = providerStatus?.status === "connected";
  const isModelInstalled =
    isConnected &&
    installedModels !== null &&
    modelMatchesInstalled(agent.model_name, installedModels);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <Button asChild variant="ghost" size="sm" className="-ml-2 mb-2 text-muted-foreground">
            <Link href={`/agents/${agent.id}`}>
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Configuration
            </Link>
          </Button>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
              {agent.name}
            </h1>
            <Badge variant="neutral" className="font-mono text-[11px]">
              {agent.provider}:{agent.model_name}
            </Badge>
            {!agent.is_active ? (
              <Badge
                variant="outline"
                className="border-red-500/30 text-[11px] text-red-600 dark:text-red-400"
              >
                Inactive
              </Badge>
            ) : null}
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            Temperature {agent.temperature} · Max tokens {agent.max_tokens}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {checkingRuntime ? (
            <Badge variant="outline" className="text-[11px]">
              <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
              Checking Ollama
            </Badge>
          ) : isConnected ? (
            <Badge variant="accent" className="text-[11px]">
              <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
              Ollama {providerStatus?.version ?? "connected"}
            </Badge>
          ) : (
            <Badge
              variant="outline"
              className="border-red-500/30 bg-red-500/10 text-[11px] text-red-700 dark:text-red-300"
            >
              <AlertCircle className="h-3 w-3" aria-hidden="true" />
              Ollama disconnected
            </Badge>
          )}

          {!checkingRuntime && isConnected ? (
            isModelInstalled ? (
              <Badge variant="accent" className="text-[11px]">
                Model ready
              </Badge>
            ) : (
              <Badge
                variant="outline"
                className="border-amber-500/40 bg-amber-500/10 text-[11px] text-amber-700 dark:text-amber-300"
              >
                Model not installed
              </Badge>
            )
          ) : null}

          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2 text-xs"
            onClick={() => void refreshRuntimeStatus()}
            disabled={checkingRuntime}
            aria-label="Refresh Ollama status"
          >
            <RefreshCw className={`h-3 w-3 ${checkingRuntime ? "animate-spin" : ""}`} />
          </Button>
        </div>
      </div>

      <Card className="flex flex-col">
        <CardHeader className="flex flex-row items-center justify-between gap-2 space-y-0 border-b border-border py-3.5">
          <div>
            <CardTitle className="text-sm">Playground</CardTitle>
            <CardDescription>
              Executes against Ollama with your agent&apos;s explicitly enabled tools.
            </CardDescription>
          </div>
          {messages.length > 0 ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-7 px-2.5 text-xs text-muted-foreground"
              onClick={() => {
                setMessages([]);
                setRunError(null);
              }}
              disabled={sending}
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              Clear
            </Button>
          ) : null}
        </CardHeader>

        <CardContent className="flex flex-col gap-4 pt-5">
          <div
            className="min-h-[260px] max-h-[560px] space-y-4 overflow-y-auto rounded-md border border-border bg-muted/20 p-4"
            aria-live="polite"
          >
            {messages.length === 0 ? (
              <div className="flex h-[220px] flex-col items-center justify-center text-center">
                <div className="mb-3 flex h-9 w-9 items-center justify-center rounded-md border border-border bg-background text-muted-foreground">
                  <Bot className="h-4 w-4" aria-hidden="true" />
                </div>
                <p className="text-sm font-medium text-foreground">Ready to run</p>
                <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted-foreground">
                  Send a message below to generate a real response from{" "}
                  <code className="font-mono text-foreground">{agent.model_name}</code>.
                </p>
              </div>
            ) : (
              messages.map((msg) => {
                const toolCalls = msg.toolCalls ?? [];
                const sources = msg.retrieval?.sources ?? [];
                const memoryCount = msg.retrieval?.memory_count ?? 0;
                return (
                  <div key={msg.id} className="space-y-2.5">
                    {msg.role === "assistant" && (sources.length > 0 || memoryCount > 0) ? (
                      <div className="space-y-2 rounded-md border border-border bg-background/80 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-medium text-foreground">
                          <span className="inline-flex items-center gap-1.5">
                            <BookOpen
                              className="h-3.5 w-3.5 text-muted-foreground"
                              aria-hidden="true"
                            />
                            Retrieved Context
                          </span>
                          <span className="inline-flex flex-wrap items-center gap-2 font-mono text-[10px] text-muted-foreground">
                            {sources.length > 0 ? (
                              <span>
                                {sources.length} {sources.length === 1 ? "source" : "sources"}
                              </span>
                            ) : null}
                            {memoryCount > 0 ? (
                              <span className="inline-flex items-center gap-1">
                                <Brain className="h-3 w-3" aria-hidden="true" />
                                {memoryCount} {memoryCount === 1 ? "memory" : "memories"}
                              </span>
                            ) : null}
                            {msg.retrieval?.retrieval_duration_ms !== null &&
                            msg.retrieval?.retrieval_duration_ms !== undefined ? (
                              <span>{formatDuration(msg.retrieval.retrieval_duration_ms)}</span>
                            ) : null}
                          </span>
                        </div>
                        {sources.length > 0 ? (
                          <ul className="space-y-1.5">
                            {sources.map((src) => (
                              <li
                                key={src.chunk_id}
                                className="space-y-1 rounded border border-border bg-muted/30 px-2.5 py-2 text-[11px]"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <span className="font-medium text-foreground">
                                      {src.source_filename}
                                    </span>
                                    {src.page_number !== null ? (
                                      <Badge variant="outline" className="font-mono text-[10px]">
                                        p. {src.page_number}
                                      </Badge>
                                    ) : null}
                                  </div>
                                  <Badge variant="accent" className="font-mono text-[10px]">
                                    score {src.similarity_score.toFixed(3)}
                                  </Badge>
                                </div>
                                <p className="line-clamp-3 text-[11px] leading-relaxed text-muted-foreground">
                                  {src.excerpt}
                                </p>
                              </li>
                            ))}
                          </ul>
                        ) : null}
                      </div>
                    ) : null}

                    {msg.role === "assistant" && toolCalls.length > 0 ? (
                      <div className="space-y-2 rounded-md border border-border bg-background/80 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-medium text-foreground">
                          <span className="inline-flex items-center gap-1.5">
                            <Wrench className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
                            Execution Summary
                          </span>
                          <span className="font-mono text-[10px] text-muted-foreground">
                            {toolCalls.length}{" "}
                            {toolCalls.length === 1 ? "tool call" : "tool calls"} executed ·{" "}
                            {formatDuration(msg.totalToolDurationMs)} tool time
                          </span>
                        </div>

                        <div className="space-y-2">
                          {toolCalls.map((call) => {
                            const failed = call.status === "failed";
                            return (
                              <div
                                key={call.id}
                                className={`space-y-1.5 rounded-md border p-2.5 text-xs ${
                                  failed
                                    ? "border-red-500/30 bg-red-500/5"
                                    : "border-border bg-muted/30"
                                }`}
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="font-mono text-[10px] text-muted-foreground">
                                      R{call.round_number}·#{call.sequence_number}
                                    </span>
                                    <span className="font-mono font-semibold text-foreground">
                                      {call.tool_name}
                                    </span>
                                    <Badge
                                      variant={failed ? "outline" : "accent"}
                                      className={
                                        failed
                                          ? "border-red-500/30 bg-red-500/10 text-[10px] text-red-700 dark:text-red-300"
                                          : "text-[10px]"
                                      }
                                    >
                                      {failed ? "Failed" : "Succeeded"}
                                    </Badge>
                                  </div>
                                  <span className="font-mono text-[10px] text-muted-foreground">
                                    {formatDuration(call.duration_ms)}
                                  </span>
                                </div>

                                <div className="grid gap-1.5 sm:grid-cols-2">
                                  <div>
                                    <p className="mb-0.5 text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                                      Requested Arguments
                                    </p>
                                    <pre className="overflow-x-auto rounded border border-border bg-background px-2 py-1.5 font-mono text-[10px] text-foreground">
                                      {formatJson(call.arguments)}
                                    </pre>
                                  </div>
                                  <div>
                                    <p className="mb-0.5 text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                                      {failed ? "Error Output" : "Tool Result"}
                                    </p>
                                    <pre
                                      className={`overflow-x-auto rounded border px-2 py-1.5 font-mono text-[10px] ${
                                        failed
                                          ? "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300"
                                          : "border-border bg-background text-foreground"
                                      }`}
                                    >
                                      {failed
                                        ? `${call.error_code ?? "error"}: ${call.error_message ?? "Tool failed"}`
                                        : formatJson(call.output)}
                                    </pre>
                                  </div>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    ) : null}

                    <div className="space-y-1.5">
                      <div className="flex items-center gap-2 text-[11px] font-medium text-muted-foreground">
                        {msg.role === "user" ? (
                          <>
                            <User className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>You</span>
                          </>
                        ) : (
                          <>
                            <Bot className="h-3.5 w-3.5 text-accent-brand" aria-hidden="true" />
                            <span className="text-foreground">{agent.name}</span>
                            <Badge variant="outline" className="text-[10px]">
                              Final response
                            </Badge>
                            {msg.modelName ? (
                              <span className="font-mono text-[10px]">({msg.modelName})</span>
                            ) : null}
                          </>
                        )}
                      </div>
                      <div
                        className={`whitespace-pre-wrap rounded-md border px-3.5 py-2.5 text-sm leading-relaxed ${
                          msg.role === "user"
                            ? "border-border bg-background text-foreground"
                            : "border-accent-brand/20 bg-card text-foreground"
                        }`}
                      >
                        {msg.content}
                      </div>
                      {msg.role === "assistant" ? (
                        <div className="flex flex-wrap items-center gap-3 pl-1 font-mono text-[10px] text-muted-foreground">
                          <span>duration: {formatDuration(msg.totalDurationMs)}</span>
                          {msg.promptTokens !== null && msg.promptTokens !== undefined ? (
                            <span>prompt: {msg.promptTokens} tok</span>
                          ) : null}
                          {msg.completionTokens !== null && msg.completionTokens !== undefined ? (
                            <span>completion: {msg.completionTokens} tok</span>
                          ) : null}
                        </div>
                      ) : null}
                    </div>
                  </div>
                );
              })
            )}

            {sending ? (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                Waiting for {agent.model_name} response…
              </div>
            ) : null}
          </div>

          {runError ? (
            <div
              role="alert"
              className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-700 dark:text-red-300"
            >
              {runError}
            </div>
          ) : null}

          <form onSubmit={handleSend} className="space-y-3">
            <Textarea
              placeholder={
                agent.is_active
                  ? "Write a message for this agent…"
                  : "Activate this agent in configuration before running."
              }
              value={input}
              onChange={(event) => setInput(event.target.value)}
              disabled={sending || !agent.is_active}
              className="min-h-[96px]"
              aria-label="Message input"
            />
            <div className="flex items-center justify-between gap-2">
              <p className="text-[11px] text-muted-foreground">
                {!checkingRuntime && isConnected && !isModelInstalled
                  ? `Pull "${agent.model_name}" in Ollama locally to run this agent.`
                  : "Responses and tool calls are persisted to execution history."}
              </p>
              <Button type="submit" size="sm" disabled={sending || !agent.is_active}>
                {sending ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    Running…
                  </>
                ) : (
                  <>
                    <Send className="h-3.5 w-3.5" aria-hidden="true" />
                    Send
                  </>
                )}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <ExecutionHistoryPanel agentId={agent.id} refreshToken={historyRefreshToken} />
    </div>
  );
}
