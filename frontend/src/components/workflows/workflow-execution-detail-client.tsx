"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Ban, BookOpen, Brain, LayoutGrid, List, Loader2, ShieldAlert } from "lucide-react";

import { WorkflowEditor } from "@/components/workflows/workflow-editor";
import {
  formatDateTime,
  formatDurationMs,
  WorkflowStatusBadge,
} from "@/components/workflows/workflow-status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiClientError, agentsApi, executionsApi, workflowsApi } from "@/lib/api-client";
import { isTerminalExecutionStatus, pollExecutionStatus } from "@/lib/workflows/execution";
import type { Agent } from "@/types/agent";
import type { ExecutionRecord } from "@/types/execution";
import type { Workflow, WorkflowExecution } from "@/types/workflow";

interface WorkflowExecutionDetailClientProps {
  workflowId: string;
  executionId: string;
}

export function WorkflowExecutionDetailClient({
  workflowId,
  executionId,
}: WorkflowExecutionDetailClientProps) {
  const router = useRouter();
  const [execution, setExecution] = useState<WorkflowExecution | null>(null);
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [viewMode, setViewMode] = useState<"visual" | "steps">("visual");
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [stepDetails, setStepDetails] = useState<Record<string, ExecutionRecord>>({});
  const [loadingDetailId, setLoadingDetailId] = useState<string | null>(null);

  useEffect(() => {
    if (
      !execution ||
      isTerminalExecutionStatus(execution.status) ||
      execution.status === "awaiting_approval"
    ) {
      return;
    }
    const controller = new AbortController();
    void pollExecutionStatus({
      executionId: execution.id,
      fetchExecution: (id) => workflowsApi.getExecution(id),
      onUpdate: (updated) => setExecution(updated),
      signal: controller.signal,
      intervalMs: 1500,
    });
    return () => controller.abort();
  }, [execution]);

  async function handleCancel() {
    if (!execution) return;
    setCancelling(true);
    try {
      const updated = await workflowsApi.cancelExecution(execution.id);
      setExecution(updated);
    } catch (error) {
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to cancel execution."
      );
    } finally {
      setCancelling(false);
    }
  }

  async function handleLoadStepDetail(agentExecutionId: string) {
    if (stepDetails[agentExecutionId]) {
      setStepDetails((prev) => {
        const next = { ...prev };
        delete next[agentExecutionId];
        return next;
      });
      return;
    }
    setLoadingDetailId(agentExecutionId);
    try {
      const record = await executionsApi.get(agentExecutionId);
      setStepDetails((prev) => ({ ...prev, [agentExecutionId]: record }));
    } catch {
      // Leave collapsed on error; user can retry.
    } finally {
      setLoadingDetailId(null);
    }
  }

  useEffect(() => {
    let active = true;
    Promise.all([
      workflowsApi.getExecution(executionId),
      workflowsApi.get(workflowId),
      agentsApi.list({ limit: 100, offset: 0 }),
    ])
      .then(([exec, wf, ag]) => {
        if (!active) return;
        setExecution(exec);
        setWorkflow(wf);
        setAgents(ag.items);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setErrorMessage(
          error instanceof ApiClientError ? error.message : "Workflow execution not found."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [executionId, workflowId, router]);

  if (loading) {
    return (
      <Card>
        <CardHeader>
          <div className="h-5 w-48 animate-pulse rounded bg-muted" />
        </CardHeader>
        <CardContent>
          <div className="h-40 w-full animate-pulse rounded bg-muted" />
        </CardContent>
      </Card>
    );
  }

  if (errorMessage || !execution) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Execution unavailable</CardTitle>
          <CardDescription>{errorMessage ?? "Could not load execution details."}</CardDescription>
        </CardHeader>
        <CardContent>
          <Button asChild variant="outline" size="sm">
            <Link href={`/workflows/${workflowId}`}>
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Workflow
            </Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Button asChild variant="ghost" size="sm" className="-ml-2 mb-2 text-muted-foreground">
            <Link href={`/workflows/${workflowId}`}>
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Workflow
            </Link>
          </Button>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
              Workflow Execution
            </h1>
            <WorkflowStatusBadge status={execution.status} />
          </div>
          <p className="mt-1 font-mono text-[11px] text-muted-foreground">
            id: {execution.id} · duration: {formatDurationMs(execution.duration_ms)} · started:{" "}
            {formatDateTime(execution.started_at)}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {execution.status === "awaiting_approval" ? (
            <Button asChild size="sm">
              <Link href="/approvals">
                <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                Review approval
              </Link>
            </Button>
          ) : null}
          {execution.status === "pending" ||
          execution.status === "queued" ||
          execution.status === "running" ||
          execution.status === "awaiting_approval" ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={cancelling}
              onClick={() => void handleCancel()}
            >
              <Ban className="h-3.5 w-3.5" aria-hidden="true" />
              {cancelling ? "Cancelling…" : "Cancel"}
            </Button>
          ) : null}
          <div className="inline-flex rounded-md border border-border bg-card p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setViewMode("visual")}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-medium transition-colors ${
              viewMode === "visual"
                ? "bg-muted text-foreground"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <LayoutGrid className="h-3.5 w-3.5" aria-hidden="true" />
            Visual Trace
          </button>
          <button
            type="button"
            onClick={() => setViewMode("steps")}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-medium transition-colors ${
              viewMode === "steps"
                ? "bg-muted text-foreground"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <List className="h-3.5 w-3.5" aria-hidden="true" />
            Step List
          </button>
          </div>
        </div>
      </div>

      {viewMode === "visual" && workflow ? (
        <WorkflowEditor
          initialWorkflow={workflow}
          ownedAgents={agents}
          initialExecution={execution}
          readOnly
        />
      ) : null}

      {viewMode === "steps" || !workflow ? (
        <>

      <Card>
        <CardHeader>
          <CardTitle>Original Input</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="whitespace-pre-wrap rounded-md border border-border bg-muted/20 p-3.5 text-sm text-foreground">
            {String(execution.input_json?.message ?? "—")}
          </div>
        </CardContent>
      </Card>

      {execution.status === "failed" || execution.status === "cancelled" ? (
        <Card className="border-red-500/30">
          <CardHeader>
            <CardTitle className="text-red-600 dark:text-red-400">
              {execution.error_code ?? execution.status}
            </CardTitle>
            <CardDescription>{execution.error_message ?? "Execution did not finish."}</CardDescription>
          </CardHeader>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Executed Steps</CardTitle>
          <CardDescription>
            {execution.completed_nodes} of {execution.total_nodes} agent nodes completed.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {execution.steps.length === 0 ? (
            <p className="text-xs text-muted-foreground">No steps recorded.</p>
          ) : (
            execution.steps.map((step) => (
              <div key={step.id} className="space-y-2.5 rounded-md border border-border p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="neutral" className="font-mono text-[10px]">
                      #{step.sequence_number}
                    </Badge>
                    <span className="font-mono text-xs font-semibold text-foreground">
                      {step.node_key}
                    </span>
                    {step.agent_name ? (
                      <span className="text-xs text-muted-foreground">({step.agent_name})</span>
                    ) : null}
                    <WorkflowStatusBadge status={step.status} />
                  </div>
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {formatDurationMs(step.duration_ms)}
                  </span>
                </div>

                {step.agent_execution_id ? (
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-center gap-3">
                      <p className="font-mono text-[10px] text-muted-foreground">
                        agent_execution_id: {step.agent_execution_id}
                      </p>
                      <button
                        type="button"
                        onClick={() => void handleLoadStepDetail(step.agent_execution_id!)}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-muted-foreground hover:text-foreground"
                        disabled={loadingDetailId === step.agent_execution_id}
                      >
                        {loadingDetailId === step.agent_execution_id ? (
                          <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                        ) : (
                          <BookOpen className="h-3 w-3" aria-hidden="true" />
                        )}
                        {stepDetails[step.agent_execution_id]
                          ? "Hide sources & metadata"
                          : "Inspect sources & metadata"}
                      </button>
                    </div>
                    {stepDetails[step.agent_execution_id] ? (
                      <div className="space-y-1.5 rounded border border-border bg-muted/20 p-2.5 text-[11px]">
                        <div className="flex flex-wrap items-center gap-2 text-muted-foreground">
                          <span className="inline-flex items-center gap-1">
                            <BookOpen className="h-3 w-3" aria-hidden="true" />
                            {stepDetails[step.agent_execution_id].retrieval?.sources.length ?? 0}{" "}
                            sources
                          </span>
                          <span className="inline-flex items-center gap-1">
                            <Brain className="h-3 w-3" aria-hidden="true" />
                            {stepDetails[step.agent_execution_id].retrieval?.memory_count ?? 0}{" "}
                            memories
                          </span>
                          <span className="font-mono text-[10px]">
                            tools: {stepDetails[step.agent_execution_id].tool_call_count}
                          </span>
                        </div>
                        {(stepDetails[step.agent_execution_id].retrieval?.sources ?? []).length >
                        0 ? (
                          <ul className="space-y-1 pt-1">
                            {stepDetails[step.agent_execution_id].retrieval!.sources.map((src) => (
                              <li
                                key={src.chunk_id}
                                className="rounded border border-border bg-background px-2 py-1.5"
                              >
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-medium text-foreground">
                                    {src.source_filename}
                                    {src.page_number !== null ? ` (p. ${src.page_number})` : ""}
                                  </span>
                                  <span className="font-mono text-[10px] text-accent-brand">
                                    score {src.similarity_score.toFixed(3)}
                                  </span>
                                </div>
                                <p className="mt-0.5 line-clamp-2 text-[10px] text-muted-foreground">
                                  {src.excerpt}
                                </p>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="text-[10px] text-muted-foreground">
                            No document sources retrieved for this step.
                          </p>
                        )}
                      </div>
                    ) : null}
                  </div>
                ) : null}

                <div className="grid gap-2.5 sm:grid-cols-2">
                  <div className="space-y-1">
                    <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                      Step Input Prompt
                    </p>
                    <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded border border-border bg-muted/25 p-2.5 font-mono text-[11px] text-foreground">
                      {String(step.input_json?.prompt ?? "—")}
                    </pre>
                  </div>
                  <div className="space-y-1">
                    <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                      {step.status === "failed" ? "Error" : "Step Output"}
                    </p>
                    <pre
                      className={`max-h-48 overflow-auto whitespace-pre-wrap rounded border p-2.5 font-mono text-[11px] ${
                        step.status === "failed"
                          ? "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300"
                          : "border-border bg-background text-foreground"
                      }`}
                    >
                      {step.status === "failed"
                        ? `${step.error_code ?? "error"}: ${step.error_message ?? "Failed"}`
                        : String(step.output_json?.response ?? "—")}
                    </pre>
                  </div>
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>

      {execution.output_json?.final_output ? (
        <Card>
          <CardHeader>
            <CardTitle>Final Output</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="whitespace-pre-wrap rounded-md border border-accent-brand/20 bg-card p-4 text-sm leading-relaxed text-foreground">
              {String(execution.output_json.final_output)}
            </div>
          </CardContent>
        </Card>
      ) : null}
        </>
      ) : null}
    </div>
  );
}
