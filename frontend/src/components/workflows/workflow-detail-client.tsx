"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, LayoutGrid, Play, Trash2 } from "lucide-react";

import { WorkflowForm } from "@/components/workflows/workflow-form";
import {
  formatDateTime,
  formatDurationMs,
  WorkflowStatusBadge,
} from "@/components/workflows/workflow-status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { ApiClientError, agentsApi, workflowsApi } from "@/lib/api-client";
import type { Agent } from "@/types/agent";
import type { Workflow, WorkflowCreateInput, WorkflowExecution } from "@/types/workflow";

interface WorkflowDetailClientProps {
  workflowId: string;
}

export function WorkflowDetailClient({ workflowId }: WorkflowDetailClientProps) {
  const router = useRouter();
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [executions, setExecutions] = useState<WorkflowExecution[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState(false);
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([
      workflowsApi.get(workflowId),
      agentsApi.list({ limit: 100, offset: 0 }),
      workflowsApi.listExecutions(workflowId, { limit: 10, offset: 0 }),
    ])
      .then(([wf, ag, ex]) => {
        if (!active) return;
        setWorkflow(wf);
        setAgents(ag.items);
        setExecutions(ex.items);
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

  async function handleUpdate(payload: WorkflowCreateInput) {
    setServerError(null);
    setSavedNotice(false);
    try {
      const updated = await workflowsApi.update(workflowId, payload);
      setWorkflow(updated);
      setSavedNotice(true);
      setEditing(false);
    } catch (error) {
      setServerError(
        error instanceof ApiClientError ? error.message : "Failed to update workflow."
      );
    }
  }

  async function handleDelete() {
    try {
      await workflowsApi.delete(workflowId);
      router.push("/workflows");
    } catch (error) {
      setServerError(
        error instanceof ApiClientError ? error.message : "Failed to delete workflow."
      );
    }
  }

  if (loading) {
    return (
      <Card>
        <CardHeader className="space-y-2">
          <div className="h-5 w-48 animate-pulse rounded bg-muted" />
          <div className="h-3 w-72 animate-pulse rounded bg-muted" />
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
          <CardDescription>{loadError ?? "This workflow could not be found."}</CardDescription>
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

  const agentNameById = new Map(agents.map((a) => [a.id, a.name]));

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <Button asChild variant="ghost" size="sm" className="-ml-2 mb-2 text-muted-foreground">
            <Link href="/workflows">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Workflows
            </Link>
          </Button>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
              {workflow.name}
            </h1>
            <Badge variant={workflow.is_active ? "accent" : "outline"}>
              {workflow.is_active ? "Active" : "Inactive"}
            </Badge>
            <Badge variant="neutral" className="font-mono text-[10px]">
              {workflow.agent_node_count} agents
            </Badge>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {workflow.description ?? "No description provided."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button asChild size="sm">
            <Link href={`/workflows/${workflow.id}/edit`}>
              <LayoutGrid className="h-3.5 w-3.5" aria-hidden="true" />
              Open Visual Editor
            </Link>
          </Button>
          <Button asChild variant="outline" size="sm">
            <Link href={`/workflows/${workflow.id}/run`}>
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              Run Workflow
            </Link>
          </Button>
          <Button variant="outline" size="sm" onClick={() => setEditing((v) => !v)}>
            {editing ? "Close form" : "Quick edit"}
          </Button>
          <Dialog>
            <DialogTrigger asChild>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="border-red-500/30 text-red-600 hover:bg-red-500/10 dark:text-red-400"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                Delete
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Delete workflow?</DialogTitle>
                <DialogDescription>
                  This permanently deletes{" "}
                  <span className="font-medium text-foreground">{workflow.name}</span> and all its
                  executions.
                </DialogDescription>
              </DialogHeader>
              <DialogFooter>
                <DialogClose asChild>
                  <Button type="button" variant="outline" size="sm">
                    Cancel
                  </Button>
                </DialogClose>
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void handleDelete()}
                  className="bg-red-600 text-white hover:bg-red-700"
                >
                  Confirm delete
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        </div>
      </div>

      {savedNotice ? (
        <div
          role="status"
          className="rounded-md border border-accent-brand/25 bg-accent-brand/10 px-3.5 py-2 text-xs text-accent-brand"
        >
          Workflow updated.
        </div>
      ) : null}

      {editing ? (
        <WorkflowForm
          ownedAgents={agents}
          initialWorkflow={workflow}
          submitLabel="Save workflow"
          onSubmit={handleUpdate}
          onCancel={() => setEditing(false)}
          serverError={serverError}
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Nodes</CardTitle>
              <CardDescription>Validated DAG node definitions.</CardDescription>
            </CardHeader>
            <CardContent>
              <ul className="divide-y divide-border rounded-md border border-border">
                {workflow.nodes.map((node) => (
                  <li key={node.key} className="space-y-1 p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-foreground">{node.key}</span>
                      <Badge variant="outline" className="text-[10px]">
                        {node.type}
                      </Badge>
                    </div>
                    {node.type === "agent" && node.agent_id ? (
                      <p className="text-muted-foreground">
                        Agent: {agentNameById.get(node.agent_id) ?? node.agent_id}
                      </p>
                    ) : null}
                    {node.config?.prompt_template ? (
                      <p className="truncate font-mono text-[11px] text-muted-foreground">
                        {node.config.prompt_template}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Edges & Routing</CardTitle>
              <CardDescription>Explicit execution transitions and conditions.</CardDescription>
            </CardHeader>
            <CardContent>
              <ul className="divide-y divide-border rounded-md border border-border">
                {workflow.edges.map((edge, idx) => (
                  <li key={`${edge.source}-${edge.target}-${idx}`} className="space-y-1 p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-medium text-foreground">
                        {edge.source} → {edge.target}
                      </span>
                      {edge.is_default ? (
                        <Badge variant="outline" className="text-[10px]">
                          default
                        </Badge>
                      ) : edge.condition ? (
                        <Badge variant="neutral" className="font-mono text-[10px]">
                          p={edge.priority}
                        </Badge>
                      ) : null}
                    </div>
                    {edge.condition && !edge.is_default ? (
                      <p className="font-mono text-[11px] text-muted-foreground">
                        when {edge.condition.field} {edge.condition.operator}{" "}
                        {edge.condition.value ? `"${edge.condition.value}"` : ""}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </div>
      )}

      <Card id="history">
        <CardHeader>
          <CardTitle>Execution History</CardTitle>
          <CardDescription>
            Recent LangGraph runs. Inspect any run on the visual graph without modifying the
            saved workflow.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {executions.length === 0 ? (
            <div className="rounded-md border border-dashed border-border bg-muted/20 px-6 py-10 text-center text-xs text-muted-foreground">
              No workflow executions yet. Click <strong>Run Workflow</strong> to start one.
            </div>
          ) : (
            <ul className="divide-y divide-border rounded-md border border-border">
              {executions.map((exec) => (
                <li
                  key={exec.id}
                  className="flex flex-wrap items-center justify-between gap-3 p-3.5 text-xs"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <WorkflowStatusBadge status={exec.status} />
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {exec.id.slice(0, 8)}
                      </span>
                      <span className="font-mono text-[11px] text-muted-foreground">
                        {exec.completed_nodes}/{exec.total_nodes} nodes
                      </span>
                      <span className="font-mono text-[11px] text-muted-foreground">
                        {formatDurationMs(exec.duration_ms)}
                      </span>
                    </div>
                    <p className="truncate text-muted-foreground">
                      {String(exec.input_json?.message ?? "—")}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="text-[11px] text-muted-foreground">
                      {formatDateTime(exec.created_at)}
                    </span>
                    <Link
                      href={`/workflows/${workflow.id}/executions/${exec.id}`}
                      className="inline-flex items-center gap-1 font-medium text-foreground hover:text-accent-brand"
                    >
                      Inspect
                      <ArrowRight className="h-3 w-3" aria-hidden="true" />
                    </Link>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
