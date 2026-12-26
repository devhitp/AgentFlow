import { Suspense } from "react";

import { RunDetailClient } from "@/components/evaluations/run-detail-client";
import { AppShell } from "@/components/layout/app-shell";
import { Card, CardContent, CardHeader } from "@/components/ui/card";

interface EvaluationRunDetailPageProps {
  params: Promise<{ id: string }>;
}

async function RunDetailLoader({ params }: EvaluationRunDetailPageProps) {
  const { id } = await params;
  return <RunDetailClient runId={id} />;
}

export default function EvaluationRunDetailPage({ params }: EvaluationRunDetailPageProps) {
  return (
    <AppShell pageTitle="Evaluation Run">
      <div className="mx-auto max-w-6xl">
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
          <RunDetailLoader params={params} />
        </Suspense>
      </div>
    </AppShell>
  );
}
