import { Suspense } from "react";

import { DatasetDetailClient } from "@/components/evaluations/dataset-detail-client";
import { AppShell } from "@/components/layout/app-shell";
import { Card, CardContent, CardHeader } from "@/components/ui/card";

interface EvaluationDatasetDetailPageProps {
  params: Promise<{ id: string }>;
}

async function DatasetDetailLoader({ params }: EvaluationDatasetDetailPageProps) {
  const { id } = await params;
  return <DatasetDetailClient datasetId={id} />;
}

export default function EvaluationDatasetDetailPage({ params }: EvaluationDatasetDetailPageProps) {
  return (
    <AppShell pageTitle="Dataset Detail">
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
          <DatasetDetailLoader params={params} />
        </Suspense>
      </div>
    </AppShell>
  );
}
