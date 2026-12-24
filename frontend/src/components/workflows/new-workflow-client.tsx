"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, LayoutGrid, List } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { WorkflowEditor } from "@/components/workflows/workflow-editor";
import { WorkflowForm } from "@/components/workflows/workflow-form";
import { ApiClientError, agentsApi, workflowsApi } from "@/lib/api-client";
import type { Agent } from "@/types/agent";
import type { WorkflowCreateInput } from "@/types/workflow";

export function NewWorkflowClient() {
  const router = useRouter();
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(true);
  const [serverError, setServerError] = useState<string | null>(null);
  const [mode, setMode] = useState<"visual" | "form">("visual");

  useEffect(() => {
    let active = true;
    agentsApi
      .list({ limit: 100, offset: 0 })
      .then((res) => {
        if (active) setAgents(res.items);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setServerError(error instanceof ApiClientError ? error.message : "Failed to load agents.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [router]);

  async function handleCreate(payload: WorkflowCreateInput) {
    setServerError(null);
    try {
      const created = await workflowsApi.create(payload);
      router.push(`/workflows/${created.id}/edit`);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setServerError(
        error instanceof ApiClientError ? error.message : "Failed to create workflow."
      );
    }
  }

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

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Button asChild variant="ghost" size="sm" className="-ml-2 text-muted-foreground">
            <Link href="/workflows">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Workflows
            </Link>
          </Button>
          <span className="text-sm font-semibold text-foreground">New Workflow</span>
        </div>

        <div className="inline-flex rounded-md border border-border bg-card p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setMode("visual")}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-medium transition-colors ${
              mode === "visual"
                ? "bg-muted text-foreground"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <LayoutGrid className="h-3.5 w-3.5" aria-hidden="true" />
            Visual Builder
          </button>
          <button
            type="button"
            onClick={() => setMode("form")}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-medium transition-colors ${
              mode === "form"
                ? "bg-muted text-foreground"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <List className="h-3.5 w-3.5" aria-hidden="true" />
            Form
          </button>
        </div>
      </div>

      {mode === "visual" ? (
        <WorkflowEditor
          ownedAgents={agents}
          onSaved={(saved) => router.replace(`/workflows/${saved.id}/edit`)}
        />
      ) : (
        <div className="mx-auto max-w-4xl">
          <WorkflowForm
            ownedAgents={agents}
            submitLabel="Validate & create workflow"
            onSubmit={handleCreate}
            onCancel={() => router.push("/workflows")}
            serverError={serverError}
          />
        </div>
      )}
    </div>
  );
}
