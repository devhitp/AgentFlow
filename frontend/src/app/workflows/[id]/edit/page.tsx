import { Suspense } from "react";

import { AppShell } from "@/components/layout/app-shell";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { WorkflowEditorClient } from "@/components/workflows/workflow-editor-client";

interface WorkflowEditPageProps {
  params: Promise<{ id: string }>;
}

async function WorkflowEditLoader({ params }: WorkflowEditPageProps) {
  const { id } = await params;
  return <WorkflowEditorClient workflowId={id} />;
}

export default function WorkflowEditPage({ params }: WorkflowEditPageProps) {
  return (
    <AppShell pageTitle="Visual Workflow Editor">
      <div className="mx-auto max-w-[1600px]">
        <Suspense
          fallback={
            <Card>
              <CardHeader>
                <div className="h-5 w-48 animate-pulse rounded bg-muted" />
              </CardHeader>
              <CardContent>
                <div className="h-[540px] w-full animate-pulse rounded bg-muted" />
              </CardContent>
            </Card>
          }
        >
          <WorkflowEditLoader params={params} />
        </Suspense>
      </div>
    </AppShell>
  );
}
