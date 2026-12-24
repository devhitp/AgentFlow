import { Suspense } from "react";

import { AgentPlaygroundClient } from "@/components/agents/agent-playground-client";
import { AppShell } from "@/components/layout/app-shell";
import { Card, CardContent, CardHeader } from "@/components/ui/card";

interface PlaygroundPageProps {
  params: Promise<{ id: string }>;
}

async function PlaygroundLoader({ params }: PlaygroundPageProps) {
  const { id } = await params;
  return <AgentPlaygroundClient agentId={id} />;
}

function PlaygroundFallback() {
  return (
    <Card>
      <CardHeader className="space-y-2">
        <div className="h-5 w-48 animate-pulse rounded bg-muted" />
        <div className="h-3 w-72 animate-pulse rounded bg-muted" />
      </CardHeader>
      <CardContent>
        <div className="h-56 w-full animate-pulse rounded bg-muted" />
      </CardContent>
    </Card>
  );
}

export default function AgentPlaygroundPage({ params }: PlaygroundPageProps) {
  return (
    <AppShell pageTitle="Playground">
      <div className="mx-auto max-w-4xl">
        <Suspense fallback={<PlaygroundFallback />}>
          <PlaygroundLoader params={params} />
        </Suspense>
      </div>
    </AppShell>
  );
}
