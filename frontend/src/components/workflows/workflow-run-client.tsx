"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, CheckCircle2, Loader2, Play, XCircle } from "lucide-react";

import {
  formatDurationMs,
  WorkflowStatusBadge,
} from "@/components/workflows/workflow-status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { ApiClientError, workflowsApi } from "@/lib/api-client";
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
  const [running, setRunning] = useState(false);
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

  async function handleRun(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = message.trim();
    if (!trimmed) {
      setRunError("Please enter an input message.");
      return;
    }

    setRunError(null);
    setResult(null);
    setRunning(true);
    try {
      const exec = await workflowsApi.run(workflowId, trimmed);
      setResult(exec);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setRunError(
        error instanceof ApiClientError ? error.message : "Workflow execution failed."
      );
    } finally {
      setRunning(false);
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

  const agentNodeKeys = workflow.nodes.filter((n) => n.type === "agent").map((n) => n.key);
  const completedSet = new Set(
    (result?.steps ?? []).filter((s) => s.status === "succeeded").map((s) => s.node_key)
  );
  const failedSet = new Set(
    (result?.steps ?? []).filter((s) => s.status === "failed").map((s) => s.node_key)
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
          Executes the compiled LangGraph StateGraph sequentially or along matched conditional
          branches.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Workflow Input</CardTitle>
          <CardDescription>
            Available inside node templates as{" "}
            <code className="font-mono text-foreground">{"{{input.message}}"}</code>.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleRun} className="space-y-4">
            <Textarea
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              disabled={running || !workflow.is_active}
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

            <div className="flex justify-end">
              <Button type="submit" disabled={running || !workflow.is_active}>
                {running ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    Executing workflow…
                  </>
                ) : (
                  <>
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                    Execute workflow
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
            {agentNodeKeys.map((key) => {
              const isCompleted = completedSet.has(key);
              const isFailed = failedSet.has(key);
              const isRunning = running && !isCompleted && !isFailed;
              return (
                <div
                  key={key}
                  className="inline-flex items-center gap-1.5 rounded-md border border-border bg-muted/30 px-2.5 py-1.5 font-mono text-xs"
                >
                  {isCompleted ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-accent-brand" aria-hidden="true" />
                  ) : isFailed ? (
                    <XCircle className="h-3.5 w-3.5 text-red-600 dark:text-red-400" aria-hidden="true" />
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
          <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <CardTitle>Execution Result</CardTitle>
                <WorkflowStatusBadge status={result.status} />
              </div>
              <CardDescription>
                Completed {result.completed_nodes}/{result.total_nodes} nodes in{" "}
                {formatDurationMs(result.duration_ms)}.
              </CardDescription>
            </div>
            <Button asChild variant="outline" size="sm">
              <Link href={`/workflows/${workflow.id}/executions/${result.id}`}>
                Full trace
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </Button>
          </CardHeader>
          <CardContent>
            <div className="whitespace-pre-wrap rounded-md border border-accent-brand/20 bg-card p-4 text-sm leading-relaxed text-foreground">
              {String(result.output_json?.final_output ?? "No output produced.")}
            </div>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
