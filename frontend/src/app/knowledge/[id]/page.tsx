import { Suspense } from "react";

import { AppShell } from "@/components/layout/app-shell";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { KnowledgeDetailClient } from "@/components/knowledge/knowledge-detail-client";

interface KnowledgeDetailPageProps {
  params: Promise<{ id: string }>;
}

async function KnowledgeDetailLoader({ params }: KnowledgeDetailPageProps) {
  const { id } = await params;
  return <KnowledgeDetailClient knowledgeBaseId={id} />;
}

export default function KnowledgeDetailPage({ params }: KnowledgeDetailPageProps) {
  return (
    <AppShell pageTitle="Knowledge Base">
      <div className="mx-auto max-w-5xl">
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
          <KnowledgeDetailLoader params={params} />
        </Suspense>
      </div>
    </AppShell>
  );
}
