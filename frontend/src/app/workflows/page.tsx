import Link from "next/link";
import { Plus } from "lucide-react";

import { AppShell } from "@/components/layout/app-shell";
import { WorkflowListClient } from "@/components/workflows/workflow-list-client";
import { Button } from "@/components/ui/button";

export default function WorkflowsPage() {
  return (
    <AppShell pageTitle="Workflows">
      <div className="space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div className="space-y-1">
            <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
              Workflows
            </h1>
            <p className="max-w-2xl text-sm text-muted-foreground">
              Orchestrate multiple agents in validated DAG pipelines powered by LangGraph.
            </p>
          </div>
          <Button asChild size="sm" className="w-fit">
            <Link href="/workflows/new">
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              New workflow
            </Link>
          </Button>
        </div>

        <WorkflowListClient />
      </div>
    </AppShell>
  );
}
