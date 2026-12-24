"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft } from "lucide-react";

import { WorkflowForm } from "@/components/workflows/workflow-form";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { ApiClientError, agentsApi, workflowsApi } from "@/lib/api-client";
import type { Agent } from "@/types/agent";
import type { WorkflowCreateInput } from "@/types/workflow";

export function NewWorkflowClient() {
  const router = useRouter();
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(true);
  const [serverError, setServerError] = useState<string | null>(null);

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
      router.push(`/workflows/${created.id}`);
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
    <div className="space-y-5">
      <div>
        <Button asChild variant="ghost" size="sm" className="-ml-2 mb-2 text-muted-foreground">
          <Link href="/workflows">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Workflows
          </Link>
        </Button>
        <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
          New Workflow
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Assemble owned agents into a validated LangGraph DAG.
        </p>
      </div>

      <WorkflowForm
        ownedAgents={agents}
        submitLabel="Validate & create workflow"
        onSubmit={handleCreate}
        onCancel={() => router.push("/workflows")}
        serverError={serverError}
      />
    </div>
  );
}
