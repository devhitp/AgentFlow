"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft } from "lucide-react";

import {
  formatDateTime,
  formatDurationMs,
  WorkflowStatusBadge,
} from "@/components/workflows/workflow-status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiClientError, workflowsApi } from "@/lib/api-client";
import type { WorkflowExecution } from "@/types/workflow";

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
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    workflowsApi
      .getExecution(executionId)
      .then((data) => {
        if (active) setExecution(data);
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
  }, [executionId, router]);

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
                  <p className="font-mono text-[10px] text-muted-foreground">
                    agent_execution_id: {step.agent_execution_id}
                  </p>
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
    </div>
  );
}
