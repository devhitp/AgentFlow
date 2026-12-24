"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Lock, Plus, Trash2, Workflow } from "lucide-react";

import {
  formatDateTime,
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
import { ApiClientError, workflowsApi } from "@/lib/api-client";
import type { WorkflowListItem } from "@/types/workflow";

export function WorkflowListClient() {
  const [items, setItems] = useState<WorkflowListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [unauthenticated, setUnauthenticated] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    workflowsApi
      .list({ limit: 20, offset: 0 })
      .then((res) => {
        if (!active) return;
        setItems(res.items);
        setTotal(res.total);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiClientError && error.status === 401) {
          setUnauthenticated(true);
        } else {
          setErrorMessage(
            error instanceof ApiClientError ? error.message : "Failed to load workflows."
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  async function handleDelete(workflowId: string) {
    setDeletingId(workflowId);
    setErrorMessage(null);
    try {
      await workflowsApi.delete(workflowId);
      setItems((prev) => prev.filter((wf) => wf.id !== workflowId));
      setTotal((prev) => Math.max(0, prev - 1));
    } catch (error) {
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to delete workflow."
      );
    } finally {
      setDeletingId(null);
    }
  }

  if (loading) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-busy="true">
        {Array.from({ length: 3 }).map((_, idx) => (
          <Card key={idx}>
            <CardHeader className="space-y-2">
              <div className="h-4 w-32 animate-pulse rounded bg-muted" />
              <div className="h-3 w-full animate-pulse rounded bg-muted" />
            </CardHeader>
            <CardContent>
              <div className="h-6 w-24 animate-pulse rounded bg-muted" />
            </CardContent>
          </Card>
        ))}
      </div>
    );
  }

  if (unauthenticated) {
    return (
      <Card>
        <CardContent className="flex flex-col items-center justify-center px-6 py-14 text-center">
          <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-md border border-border bg-muted/40 text-muted-foreground">
            <Lock className="h-4 w-4" aria-hidden="true" />
          </div>
          <p className="text-sm font-medium text-foreground">Sign in required</p>
          <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted-foreground">
            Workflows are scoped strictly to your authenticated account. Sign in to create and
            execute multi-agent pipelines.
          </p>
          <Button asChild size="sm" className="mt-4">
            <Link href="/login">Sign in or register</Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  if (errorMessage) {
    return (
      <Card className="border-red-500/30">
        <CardHeader>
          <CardTitle className="text-red-600 dark:text-red-400">
            Unable to load workflows
          </CardTitle>
          <CardDescription>{errorMessage}</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  if (items.length === 0) {
    return (
      <Card>
        <CardContent className="flex flex-col items-center justify-center rounded-md border border-dashed border-border bg-muted/20 px-6 py-14 text-center">
          <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-md border border-border bg-background text-muted-foreground">
            <Workflow className="h-4 w-4" aria-hidden="true" />
          </div>
          <p className="text-sm font-medium text-foreground">No workflows yet</p>
          <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted-foreground">
            Combine multiple agents into a validated LangGraph DAG with sequential or conditional
            routing.
          </p>
          <Button asChild size="sm" className="mt-4">
            <Link href="/workflows/new">
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              New workflow
            </Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <div className="text-xs text-muted-foreground">
        Showing {items.length} of {total} {total === 1 ? "workflow" : "workflows"}
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((wf) => (
          <Card
            key={wf.id}
            className="flex flex-col justify-between transition-colors hover:border-foreground/25"
          >
            <CardHeader className="space-y-2 pb-3">
              <div className="flex items-start justify-between gap-2">
                <CardTitle className="truncate text-sm font-semibold">{wf.name}</CardTitle>
                <Badge variant={wf.is_active ? "accent" : "outline"} className="shrink-0">
                  {wf.is_active ? "Active" : "Inactive"}
                </Badge>
              </div>
              <CardDescription className="line-clamp-2 min-h-[2.25rem]">
                {wf.description ?? "No description provided."}
              </CardDescription>
            </CardHeader>

            <CardContent className="space-y-3">
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                <Badge variant="neutral" className="font-mono text-[10px]">
                  {wf.agent_node_count} {wf.agent_node_count === 1 ? "agent" : "agents"}
                </Badge>
                {wf.last_execution_status ? (
                  <WorkflowStatusBadge status={wf.last_execution_status} />
                ) : (
                  <span className="text-[10px]">Never run</span>
                )}
              </div>

              <div className="flex items-center justify-between border-t border-border pt-3 text-[11px] text-muted-foreground">
                <span>Updated {formatDateTime(wf.updated_at)}</span>
                <div className="flex items-center gap-2">
                  <Dialog>
                    <DialogTrigger asChild>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7 text-muted-foreground hover:text-red-600"
                        aria-label={`Delete ${wf.name}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </DialogTrigger>
                    <DialogContent>
                      <DialogHeader>
                        <DialogTitle>Delete workflow?</DialogTitle>
                        <DialogDescription>
                          Permanently deletes{" "}
                          <span className="font-medium text-foreground">{wf.name}</span> and its
                          execution history.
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
                          disabled={deletingId === wf.id}
                          onClick={() => void handleDelete(wf.id)}
                          className="bg-red-600 text-white hover:bg-red-700"
                        >
                          {deletingId === wf.id ? "Deleting…" : "Confirm delete"}
                        </Button>
                      </DialogFooter>
                    </DialogContent>
                  </Dialog>

                  <Link
                    href={`/workflows/${wf.id}`}
                    className="inline-flex items-center gap-1 text-xs font-medium text-foreground hover:text-accent-brand"
                  >
                    Open
                    <ArrowRight className="h-3 w-3" aria-hidden="true" />
                  </Link>
                </div>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
