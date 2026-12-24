import { Suspense } from "react";

import { AppShell } from "@/components/layout/app-shell";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { WorkflowRunClient } from "@/components/workflows/workflow-run-client";

interface WorkflowRunPageProps {
  params: Promise<{ id: string }>;
}

async function WorkflowRunLoader({ params }: WorkflowRunPageProps) {
  const { id } = await params;
  return <WorkflowRunClient workflowId={id} />;
}

export default function WorkflowRunPage({ params }: WorkflowRunPageProps) {
  return (
    <AppShell pageTitle="Run Workflow">
      <div className="mx-auto max-w-4xl">
        <Suspense
          fallback={
            <Card>
              <CardHeader>
                <div className="h-5 w-48 animate-pulse rounded bg-muted" />
              </CardHeader>
              <CardContent>
                <div className="h-40 w-full animate-pulse rounded bg-muted" />
              </CardContent>
            </Card>
          }
        >
          <WorkflowRunLoader params={params} />
        </Suspense>
      </div>
    </AppShell>
  );
}
