import { Suspense } from "react";

import { AgentDetailClient } from "@/components/agents/agent-detail-client";
import { AppShell } from "@/components/layout/app-shell";
import { Card, CardContent, CardHeader } from "@/components/ui/card";

interface AgentDetailPageProps {
  params: Promise<{ id: string }>;
}

async function AgentDetailLoader({ params }: AgentDetailPageProps) {
  const { id } = await params;
  return <AgentDetailClient agentId={id} />;
}

function AgentDetailFallback() {
  return (
    <Card>
      <CardHeader className="space-y-2">
        <div className="h-5 w-48 animate-pulse rounded bg-muted" />
        <div className="h-3 w-72 animate-pulse rounded bg-muted" />
      </CardHeader>
      <CardContent>
        <div className="h-28 w-full animate-pulse rounded bg-muted" />
      </CardContent>
    </Card>
  );
}

export default function AgentDetailPage({ params }: AgentDetailPageProps) {
  return (
    <AppShell pageTitle="Agent Configuration">
      <div className="mx-auto max-w-3xl">
        <Suspense fallback={<AgentDetailFallback />}>
          <AgentDetailLoader params={params} />
        </Suspense>
      </div>
    </AppShell>
  );
}
