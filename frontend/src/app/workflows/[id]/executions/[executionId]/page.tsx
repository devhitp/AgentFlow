import { Suspense } from "react";

import { AppShell } from "@/components/layout/app-shell";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { WorkflowExecutionDetailClient } from "@/components/workflows/workflow-execution-detail-client";

interface ExecutionDetailPageProps {
  params: Promise<{ id: string; executionId: string }>;
}

async function ExecutionDetailLoader({ params }: ExecutionDetailPageProps) {
  const { id, executionId } = await params;
  return <WorkflowExecutionDetailClient workflowId={id} executionId={executionId} />;
}

export default function WorkflowExecutionDetailPage({ params }: ExecutionDetailPageProps) {
  return (
    <AppShell pageTitle="Execution Trace">
      <div className="mx-auto max-w-[1600px]">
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
          <ExecutionDetailLoader params={params} />
        </Suspense>
      </div>
    </AppShell>
  );
}
