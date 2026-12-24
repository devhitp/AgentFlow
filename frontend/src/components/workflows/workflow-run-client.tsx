"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  Ban,
  CheckCircle2,
  Loader2,
  Play,
  RefreshCw,
  ShieldAlert,
  XCircle,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import {
  formatDurationMs,
  WorkflowStatusBadge,
} from "@/components/workflows/workflow-status-badge";
import { ApiClientError, workflowsApi } from "@/lib/api-client";
import { isTerminalExecutionStatus, pollExecutionStatus } from "@/lib/workflows/execution";
import type { Workflow, WorkflowExecution } from "@/types/workflow";

interface WorkflowRunClientProps {
  workflowId: string;
}

export function WorkflowRunClient({ workflowId }: WorkflowRunClientProps) {
  const router = useRouter();
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [result, setResult] = useState<WorkflowExecution | null>(null);

  useEffect(() => {
    let active = true;
    workflowsApi
      .get(workflowId)
      .then((wf) => {
        if (active) setWorkflow(wf);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setLoadError(error instanceof ApiClientError ? error.message : "Workflow not found.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [workflowId, router]);

  useEffect(() => {
    if (
      !result ||
      isTerminalExecutionStatus(result.status) ||
      result.status === "awaiting_approval"
    ) {
      return;
    }
    const controller = new AbortController();
    void pollExecutionStatus({
      executionId: result.id,
      fetchExecution: (id) => workflowsApi.getExecution(id),
      onUpdate: (updated) => setResult(updated),
      signal: controller.signal,
      intervalMs: 1500,
    });
    return () => controller.abort();
  }, [result]);

  async function handleRun(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = message.trim();
    if (!trimmed) {
      setRunError("Please enter an input message.");
      return;
    }

    setRunError(null);
    setResult(null);
    setSubmitting(true);
    try {
      const exec = await workflowsApi.run(workflowId, trimmed);
      setResult(exec);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setRunError(
        error instanceof ApiClientError ? error.message : "Workflow execution failed to enqueue."
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCancel() {
    if (!result) return;
    setCancelling(true);
    setRunError(null);
    try {
      const updated = await workflowsApi.cancelExecution(result.id);
      setResult(updated);
    } catch (error) {
      setRunError(
        error instanceof ApiClientError ? error.message : "Failed to cancel execution."
      );
    } finally {
      setCancelling(false);
    }
  }

  async function handleRefresh() {
    if (!result) return;
    try {
      const latest = await workflowsApi.getExecution(result.id);
      setResult(latest);
    } catch {
      // Keep current view on transient refresh error.
    }
  }

  if (loading) {
    return (
      <Card>
        <CardHeader>
          <div className="h-5 w-48 animate-pulse rounded bg-muted" />
        </CardHeader>
        <CardContent>
          <div className="h-32 w-full animate-pulse rounded bg-muted" />
        </CardContent>
      </Card>
    );
  }

  if (loadError || !workflow) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Workflow unavailable</CardTitle>
          <CardDescription>{loadError ?? "This workflow could not be loaded."}</CardDescription>
        </CardHeader>
        <CardContent>
          <Button asChild variant="outline" size="sm">
            <Link href="/workflows">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Workflows
            </Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  const executableKeys = workflow.nodes
    .filter((n) => n.type === "agent" || n.type === "approval")
    .map((n) => n.key);
  const completedSet = new Set(
    (result?.steps ?? []).filter((s) => s.status === "succeeded").map((s) => s.node_key)
  );
  const failedSet = new Set(
    (result?.steps ?? []).filter((s) => s.status === "failed").map((s) => s.node_key)
  );
  const awaitingSet = new Set(
    (result?.steps ?? []).filter((s) => s.status === "awaiting_approval").map((s) => s.node_key)
  );
  const isActiveRun = Boolean(
    result &&
      (result.status === "pending" ||
        result.status === "queued" ||
        result.status === "running" ||
        result.status === "cancel_requested")
  );
  const canCancel = Boolean(
    result &&
      (result.status === "pending" ||
        result.status === "queued" ||
        result.status === "running" ||
        result.status === "awaiting_approval")
  );

  return (
    <div className="space-y-6">
      <div>
        <Button asChild variant="ghost" size="sm" className="-ml-2 mb-2 text-muted-foreground">
          <Link href={`/workflows/${workflow.id}`}>
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Workflow
          </Link>
        </Button>
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
            Run: {workflow.name}
          </h1>
          <Badge variant={workflow.is_active ? "accent" : "outline"}>
            {workflow.is_active ? "Active" : "Inactive"}
          </Badge>
        </div>
        <p className="mt-1 text-sm text-muted-foreground">
          Enqueues a durable workflow job (HTTP 202) processed asynchronously by the AgentFlow
          worker with persistent LangGraph checkpoints.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Workflow Input</CardTitle>
          <CardDescription>
            Available inside node templates as{" "}
            <code className="font-mono text-foreground">{"{{input.message}}"}</code>. Ensure{" "}
            <code className="font-mono text-foreground">python -m app.worker</code> is running to
            process queued runs.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleRun} className="space-y-4">
            <Textarea
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              disabled={submitting || !workflow.is_active}
              placeholder={
                workflow.is_active
                  ? "Describe the task for this workflow…"
                  : "Activate this workflow before running."
              }
              className="min-h-[120px]"
            />

            {runError ? (
              <div
                role="alert"
                className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-700 dark:text-red-300"
              >
                {runError}
              </div>
            ) : null}

            <div className="flex justify-end gap-2">
              <Button type="submit" disabled={submitting || !workflow.is_active}>
                {submitting ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    Enqueueing…
                  </>
                ) : (
                  <>
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                    Enqueue workflow
                  </>
                )}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Pipeline Steps</CardTitle>
          <CardDescription>Live state derived from persisted workflow step records.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          <div className="flex flex-wrap gap-2">
            {executableKeys.map((key) => {
              const isCompleted = completedSet.has(key);
              const isFailed = failedSet.has(key);
              const isAwaiting = awaitingSet.has(key);
              const isRunning = isActiveRun && result?.current_node_key === key;
              return (
                <div
                  key={key}
                  className="inline-flex items-center gap-1.5 rounded-md border border-border bg-muted/30 px-2.5 py-1.5 font-mono text-xs"
                >
                  {isCompleted ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
                  ) : isFailed ? (
                    <XCircle className="h-3.5 w-3.5 text-red-600 dark:text-red-400" aria-hidden="true" />
                  ) : isAwaiting ? (
                    <ShieldAlert className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" aria-hidden="true" />
                  ) : isRunning ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" aria-hidden="true" />
                  ) : null}
                  <span>{key}</span>
                </div>
              );
            })}
          </div>
        </CardContent>
      </Card>

      {result ? (
        <Card>
          <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <CardTitle>Execution Status</CardTitle>
                <WorkflowStatusBadge status={result.status} />
              </div>
              <CardDescription>
                Completed {result.completed_nodes}/{result.total_nodes} nodes ·{" "}
                {formatDurationMs(result.duration_ms)} · attempts{" "}
                {result.attempt_count ?? 0}/{result.max_attempts ?? 3}
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => void handleRefresh()}>
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Refresh
              </Button>
              {result.status === "awaiting_approval" ? (
                <Button asChild size="sm">
                  <Link href="/approvals">
                    <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                    Review approval
                  </Link>
                </Button>
              ) : null}
              {canCancel ? (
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
              <Button asChild variant="outline" size="sm">
                <Link href={`/workflows/${workflow.id}/executions/${result.id}`}>
                  Full trace
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {result.error_message ? (
              <div className="rounded-md border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-700 dark:text-red-300">
                {result.error_code ? `${result.error_code}: ` : ""}
                {result.error_message}
              </div>
            ) : null}
            <div className="whitespace-pre-wrap rounded-md border border-border bg-card p-4 text-sm leading-relaxed text-foreground">
              {result.status === "awaiting_approval"
                ? "Workflow is paused at a human approval checkpoint. Open the Approvals inbox to approve or reject continuation."
                : result.output_json?.final_output
                  ? String(result.output_json.final_output)
                  : isActiveRun
                    ? "Waiting for background worker execution…"
                    : "No output produced."}
            </div>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
