"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  History,
  Loader2,
  RefreshCw,
  Wrench,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiClientError, executionsApi } from "@/lib/api-client";
import type { ExecutionRecord, ExecutionStatus } from "@/types/execution";

const HISTORY_PAGE_SIZE = 10;

interface ExecutionHistoryPanelProps {
  agentId: string;
  refreshToken: number;
}

function formatDuration(ms: number | null): string {
  if (ms === null) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function truncatePreview(text: string | null, maxLen = 110): string {
  if (!text) return "—";
  const singleLine = text.replace(/\s+/g, " ").trim();
  if (singleLine.length <= maxLen) return singleLine;
  return `${singleLine.slice(0, maxLen)}…`;
}

function formatJson(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

function StatusBadge({ status }: { status: ExecutionStatus }) {
  if (status === "succeeded") {
    return (
      <Badge variant="accent" className="text-[10px]">
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        Succeeded
      </Badge>
    );
  }
  if (status === "failed") {
    return (
      <Badge
        variant="outline"
        className="border-red-500/30 bg-red-500/10 text-[10px] text-red-700 dark:text-red-300"
      >
        <AlertCircle className="h-3 w-3" aria-hidden="true" />
        Failed
      </Badge>
    );
  }
  if (status === "running") {
    return (
      <Badge variant="neutral" className="text-[10px]">
        <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
        Running
      </Badge>
    );
  }
  return (
    <Badge variant="outline" className="text-[10px]">
      <Clock className="h-3 w-3" aria-hidden="true" />
      Pending
    </Badge>
  );
}

export function ExecutionHistoryPanel({ agentId, refreshToken }: ExecutionHistoryPanelProps) {
  const [items, setItems] = useState<ExecutionRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setErrorMessage(null);
    try {
      const response = await executionsApi.listByAgent(agentId, {
        limit: HISTORY_PAGE_SIZE,
        offset,
      });
      setItems(response.items);
      setTotal(response.total);
    } catch (error) {
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to load execution history."
      );
    } finally {
      setLoading(false);
    }
  }, [agentId, offset]);

  useEffect(() => {
    let active = true;
    executionsApi
      .listByAgent(agentId, {
        limit: HISTORY_PAGE_SIZE,
        offset,
      })
      .then((response) => {
        if (!active) return;
        setItems(response.items);
        setTotal(response.total);
        setErrorMessage(null);
      })
      .catch((error) => {
        if (!active) return;
        setErrorMessage(
          error instanceof ApiClientError ? error.message : "Failed to load execution history."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [agentId, offset, refreshToken]);

  const hasPrev = offset > 0;
  const hasNext = offset + items.length < total;

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0 pb-4">
        <div className="space-y-1">
          <CardTitle className="flex items-center gap-2">
            <History className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            Execution History
          </CardTitle>
          <CardDescription>
            Persisted executions and tool-call traces scoped strictly to your account.
          </CardDescription>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-7 px-2.5 text-xs"
          onClick={() => void loadHistory()}
          disabled={loading}
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
          Refresh
        </Button>
      </CardHeader>

      <CardContent className="space-y-4">
        {loading && items.length === 0 ? (
          <div className="space-y-2" aria-busy="true">
            {Array.from({ length: 3 }).map((_, idx) => (
              <div key={idx} className="h-16 w-full animate-pulse rounded-md bg-muted" />
            ))}
          </div>
        ) : errorMessage ? (
          <div
            role="alert"
            className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-700 dark:text-red-300"
          >
            {errorMessage}
          </div>
        ) : items.length === 0 ? (
          <div className="rounded-md border border-dashed border-border bg-muted/20 px-6 py-10 text-center">
            <p className="text-sm font-medium text-foreground">No executions yet</p>
            <p className="mt-1 text-xs text-muted-foreground">
              Send a message in the Playground to create the first execution record.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            <ul className="divide-y divide-border rounded-md border border-border">
              {items.map((record) => {
                const usedTools = record.tool_call_count > 0;
                const sources = record.retrieval?.sources ?? [];
                const memoryCount = record.retrieval?.memory_count ?? 0;
                const hasRetrieval = sources.length > 0 || memoryCount > 0;
                const isExpanded = Boolean(expandedIds[record.id]);
                return (
                  <li key={record.id} className="space-y-2 p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge status={record.status} />
                        <Badge variant="outline" className="font-mono text-[10px]">
                          {record.model_name}
                        </Badge>
                        {usedTools ? (
                          <Badge variant="neutral" className="text-[10px]">
                            <Wrench className="h-3 w-3" aria-hidden="true" />
                            {record.tool_call_count}{" "}
                            {record.tool_call_count === 1 ? "tool call" : "tool calls"}
                          </Badge>
                        ) : (
                          <Badge variant="outline" className="text-[10px] text-muted-foreground">
                            LLM only
                          </Badge>
                        )}
                        {sources.length > 0 ? (
                          <Badge variant="neutral" className="text-[10px]">
                            <BookOpen className="h-3 w-3" aria-hidden="true" />
                            {sources.length} {sources.length === 1 ? "source" : "sources"}
                          </Badge>
                        ) : null}
                        {memoryCount > 0 ? (
                          <Badge variant="neutral" className="text-[10px]">
                            <Brain className="h-3 w-3" aria-hidden="true" />
                            {memoryCount} {memoryCount === 1 ? "memory" : "memories"}
                          </Badge>
                        ) : null}
                      </div>
                      <div className="flex items-center gap-3 font-mono text-[11px] text-muted-foreground">
                        <span>{formatDuration(record.total_duration_ms)}</span>
                        <span>{formatTimestamp(record.created_at)}</span>
                      </div>
                    </div>

                    <div className="grid gap-1.5 text-xs">
                      <p className="text-muted-foreground">
                        <span className="font-medium text-foreground">Input:</span>{" "}
                        {truncatePreview(record.input_message)}
                      </p>
                      {record.status === "failed" ? (
                        <p className="text-red-600 dark:text-red-400">
                          <span className="font-medium">Error:</span>{" "}
                          {record.error_message ?? record.error_code ?? "Execution failed"}
                        </p>
                      ) : (
                        <p className="text-muted-foreground">
                          <span className="font-medium text-foreground">Output:</span>{" "}
                          {truncatePreview(record.output_message)}
                        </p>
                      )}
                    </div>

                    {usedTools || hasRetrieval ? (
                      <div className="pt-1">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedIds((prev) => ({
                              ...prev,
                              [record.id]: !prev[record.id],
                            }))
                          }
                          className="inline-flex items-center gap-1 text-[11px] font-medium text-muted-foreground hover:text-foreground"
                        >
                          {isExpanded ? (
                            <ChevronDown className="h-3 w-3" aria-hidden="true" />
                          ) : (
                            <ChevronRight className="h-3 w-3" aria-hidden="true" />
                          )}
                          {isExpanded ? "Hide" : "Inspect"}{" "}
                          {usedTools && hasRetrieval
                            ? "tool calls & sources"
                            : usedTools
                              ? `tool-call sequence (${formatDuration(record.total_tool_duration_ms)} total)`
                              : "retrieved sources"}
                        </button>

                        {isExpanded ? (
                          <div className="mt-2 space-y-2">
                            {sources.length > 0 ? (
                              <ul className="space-y-1.5 rounded-md border border-border bg-muted/25 p-2.5">
                                {sources.map((src) => (
                                  <li
                                    key={src.chunk_id}
                                    className="space-y-1 rounded border border-border bg-background px-2.5 py-2 text-[11px]"
                                  >
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                      <span className="font-medium text-foreground">
                                        {src.source_filename}
                                        {src.page_number !== null ? ` (p. ${src.page_number})` : ""}
                                      </span>
                                      <Badge variant="accent" className="font-mono text-[10px]">
                                        score {src.similarity_score.toFixed(3)}
                                      </Badge>
                                    </div>
                                    <p className="line-clamp-3 text-[10px] text-muted-foreground">
                                      {src.excerpt}
                                    </p>
                                  </li>
                                ))}
                              </ul>
                            ) : null}

                            {usedTools ? (
                              <ul className="space-y-1.5 rounded-md border border-border bg-muted/25 p-2.5">
                                {record.tool_calls.map((call) => (
                                  <li
                                    key={call.id}
                                    className="flex flex-col gap-1 rounded border border-border bg-background px-2.5 py-2 text-[11px]"
                                  >
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                      <span className="font-mono font-medium text-foreground">
                                        R{call.round_number}·#{call.sequence_number} {call.tool_name}
                                      </span>
                                      <div className="flex items-center gap-2">
                                        <Badge
                                          variant={call.status === "failed" ? "outline" : "accent"}
                                          className={
                                            call.status === "failed"
                                              ? "border-red-500/30 text-[10px] text-red-600 dark:text-red-400"
                                              : "text-[10px]"
                                          }
                                        >
                                          {call.status}
                                        </Badge>
                                        <span className="font-mono text-[10px] text-muted-foreground">
                                          {formatDuration(call.duration_ms)}
                                        </span>
                                      </div>
                                    </div>
                                    <p className="font-mono text-[10px] text-muted-foreground">
                                      args: {formatJson(call.arguments)}
                                    </p>
                                    {call.status === "failed" ? (
                                      <p className="font-mono text-[10px] text-red-600 dark:text-red-400">
                                        error: {call.error_code} — {call.error_message}
                                      </p>
                                    ) : (
                                      <p className="font-mono text-[10px] text-foreground">
                                        result: {formatJson(call.output)}
                                      </p>
                                    )}
                                  </li>
                                ))}
                              </ul>
                            ) : null}
                          </div>
                        ) : null}
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
              <span>
                Showing {offset + 1}–{offset + items.length} of {total}
              </span>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-7 px-2.5 text-xs"
                  disabled={!hasPrev || loading}
                  onClick={() => setOffset((prev) => Math.max(0, prev - HISTORY_PAGE_SIZE))}
                >
                  Previous
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-7 px-2.5 text-xs"
                  disabled={!hasNext || loading}
                  onClick={() => setOffset((prev) => prev + HISTORY_PAGE_SIZE)}
                >
                  Next
                </Button>
              </div>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
