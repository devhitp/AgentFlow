"use client";

import { useEffect, useState } from "react";
import { BookOpen, Brain, Loader2, Wrench, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  formatDateTime,
  formatDurationMs,
  WorkflowStatusBadge,
} from "@/components/workflows/workflow-status-badge";
import { executionsApi } from "@/lib/api-client";
import type { ExecutionRecord } from "@/types/execution";
import type { WorkflowExecution, WorkflowStep } from "@/types/workflow";

interface ExecutionNodeDetailsProps {
  nodeKey: string;
  nodeType: string;
  nodeLabel: string;
  execution: WorkflowExecution | null;
  step: WorkflowStep | null;
  onClose?: () => void;
}

export function ExecutionNodeDetails({
  nodeKey,
  nodeType,
  nodeLabel,
  execution,
  step,
  onClose,
}: ExecutionNodeDetailsProps) {
  const [loadedState, setLoadedState] = useState<{
    id: string;
    record: ExecutionRecord | null;
  } | null>(null);

  const agentExecutionId = step?.agent_execution_id ?? null;

  useEffect(() => {
    if (!agentExecutionId) return;
    let active = true;
    executionsApi
      .get(agentExecutionId)
      .then((record) => {
        if (active) setLoadedState({ id: agentExecutionId, record });
      })
      .catch(() => {
        if (active) setLoadedState({ id: agentExecutionId, record: null });
      });

    return () => {
      active = false;
    };
  }, [agentExecutionId]);

  const loadingDetails = Boolean(agentExecutionId && loadedState?.id !== agentExecutionId);
  const agentExecution =
    agentExecutionId && loadedState?.id === agentExecutionId ? loadedState.record : null;

  const sources = agentExecution?.retrieval?.sources ?? [];
  const memoryCount = agentExecution?.retrieval?.memory_count ?? 0;

  return (
    <div className="space-y-4 text-xs">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <h3 className="truncate text-sm font-semibold text-foreground">{nodeLabel}</h3>
            <Badge variant="outline" className="text-[10px]">
              {nodeType}
            </Badge>
          </div>
          <p className="font-mono text-[10px] text-muted-foreground">{nodeKey}</p>
        </div>
        {onClose ? (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-7 w-7"
            onClick={onClose}
            aria-label="Close execution details"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
        ) : null}
      </div>

      {!step ? (
        <div className="rounded-md border border-dashed border-border bg-muted/20 p-4 text-center text-muted-foreground">
          {nodeType === "start" && execution
            ? `Workflow input: "${String(execution.input_json?.message ?? "—")}"`
            : nodeType === "end" && execution?.output_json?.final_output
              ? "Terminal node reached."
              : "No persisted step record for this node in the selected execution."}
        </div>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-muted/20 p-2.5">
            <WorkflowStatusBadge status={step.status as WorkflowExecution["status"]} />
            <span className="font-mono text-[11px] text-muted-foreground">
              {formatDurationMs(step.duration_ms)}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2 text-[10px] text-muted-foreground">
            <div>
              <p className="font-medium uppercase tracking-wide">Started</p>
              <p className="mt-0.5 text-foreground">{formatDateTime(step.started_at)}</p>
            </div>
            <div>
              <p className="font-medium uppercase tracking-wide">Completed</p>
              <p className="mt-0.5 text-foreground">{formatDateTime(step.completed_at)}</p>
            </div>
          </div>

          {step.agent_execution_id ? (
            <div className="space-y-1">
              <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                Agent Execution
              </p>
              <p className="truncate rounded border border-border bg-muted/30 px-2 py-1 font-mono text-[10px] text-foreground">
                {step.agent_execution_id}
              </p>
            </div>
          ) : null}

          <div className="space-y-1">
            <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
              Input Prompt
            </p>
            <pre className="max-h-36 overflow-auto whitespace-pre-wrap rounded border border-border bg-muted/25 p-2 font-mono text-[10px] text-foreground">
              {String(step.input_json?.prompt ?? "—")}
            </pre>
          </div>

          <div className="space-y-1">
            <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
              {step.status === "failed" ? "Error" : "Output"}
            </p>
            <pre
              className={`max-h-48 overflow-auto whitespace-pre-wrap rounded border p-2 font-mono text-[10px] ${
                step.status === "failed"
                  ? "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300"
                  : "border-border bg-background text-foreground"
              }`}
            >
              {step.status === "failed"
                ? `${step.error_code ?? "error"}: ${step.error_message ?? "Execution failed"}`
                : String(step.output_json?.response ?? "—")}
            </pre>
          </div>

          {(() => {
            const delegatedSteps = (execution?.steps ?? []).filter(
              (child) => child.parent_step_id === step.id
            );
            if (delegatedSteps.length === 0) return null;
            return (
              <div className="space-y-1.5 border-t border-border pt-3">
                <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                  Delegated Sub-Tasks ({delegatedSteps.length})
                </p>
                <ul className="space-y-1.5">
                  {delegatedSteps.map((child) => (
                    <li
                      key={child.id}
                      className="rounded border border-border bg-muted/20 p-2 text-[10px]"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-medium text-foreground">
                          {child.agent_name ?? child.node_key}
                        </span>
                        <span className="shrink-0 font-mono text-muted-foreground">
                          {formatDurationMs(child.duration_ms)}
                        </span>
                      </div>
                      <p className="mt-1 truncate text-muted-foreground">
                        Task: {String(child.input_json?.task ?? "—")}
                      </p>
                      <p className="mt-0.5 line-clamp-2 font-mono text-foreground">
                        {child.status === "failed"
                          ? `${child.error_code ?? "error"}: ${child.error_message ?? "failed"}`
                          : String(child.output_json?.response ?? "—")}
                      </p>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })()}

          {loadingDetails ? (
            <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              Loading tool &amp; retrieval metadata…
            </div>
          ) : agentExecution ? (
            <div className="space-y-2.5 border-t border-border pt-3">
              <div className="flex flex-wrap items-center gap-2 text-[10px] text-muted-foreground">
                <span className="inline-flex items-center gap-1">
                  <Wrench className="h-3 w-3" aria-hidden="true" />
                  {agentExecution.tool_call_count} tool calls
                </span>
                <span className="inline-flex items-center gap-1">
                  <BookOpen className="h-3 w-3" aria-hidden="true" />
                  {sources.length} sources
                </span>
                <span className="inline-flex items-center gap-1">
                  <Brain className="h-3 w-3" aria-hidden="true" />
                  {memoryCount} memories
                </span>
              </div>

              {sources.length > 0 ? (
                <div className="space-y-1.5">
                  <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                    Retrieved Knowledge Sources
                  </p>
                  <ul className="space-y-1.5">
                    {sources.map((src) => (
                      <li
                        key={src.chunk_id}
                        className="rounded border border-border bg-muted/25 p-2 text-[10px]"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate font-medium text-foreground">
                            {src.source_filename}
                            {src.page_number !== null ? ` (p. ${src.page_number})` : ""}
                          </span>
                          <span className="shrink-0 font-mono text-emerald-600 dark:text-emerald-400">
                            {src.similarity_score.toFixed(3)}
                          </span>
                        </div>
                        <p className="mt-1 line-clamp-3 text-muted-foreground">{src.excerpt}</p>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
