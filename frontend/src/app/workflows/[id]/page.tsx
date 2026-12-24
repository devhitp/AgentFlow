import { Suspense } from "react";

import { AppShell } from "@/components/layout/app-shell";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { WorkflowDetailClient } from "@/components/workflows/workflow-detail-client";

interface WorkflowDetailPageProps {
  params: Promise<{ id: string }>;
}

async function WorkflowDetailLoader({ params }: WorkflowDetailPageProps) {
  const { id } = await params;
  return <WorkflowDetailClient workflowId={id} />;
}

export default function WorkflowDetailPage({ params }: WorkflowDetailPageProps) {
  return (
    <AppShell pageTitle="Workflow">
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
          <WorkflowDetailLoader params={params} />
        </Suspense>
      </div>
    </AppShell>
  );
}
