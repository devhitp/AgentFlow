"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { WorkflowEditor } from "@/components/workflows/workflow-editor";
import { ApiClientError, agentsApi, workflowsApi } from "@/lib/api-client";
import type { Agent } from "@/types/agent";
import type { Workflow } from "@/types/workflow";

interface WorkflowEditorClientProps {
  workflowId: string;
}

export function WorkflowEditorClient({ workflowId }: WorkflowEditorClientProps) {
  const router = useRouter();
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([
      workflowsApi.get(workflowId),
      agentsApi.list({ limit: 100, offset: 0 }),
    ])
      .then(([wf, ag]) => {
        if (!active) return;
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
          error instanceof ApiClientError ? error.message : "Workflow not found."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [workflowId, router]);

  if (loading) {
    return (
      <Card>
        <CardHeader>
          <div className="h-5 w-48 animate-pulse rounded bg-muted" />
        </CardHeader>
        <CardContent>
          <div className="h-[540px] w-full animate-pulse rounded bg-muted" />
        </CardContent>
      </Card>
    );
  }

  if (errorMessage || !workflow) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Workflow unavailable</CardTitle>
          <CardDescription>{errorMessage ?? "This workflow could not be loaded."}</CardDescription>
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

  return (
    <WorkflowEditor
      initialWorkflow={workflow}
      ownedAgents={agents}
      onSaved={(saved) => setWorkflow(saved)}
    />
  );
}
