"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Play } from "lucide-react";

import { AgentDeleteDialog } from "@/components/agents/agent-delete-dialog";
import { AgentForm } from "@/components/agents/agent-form";
import { AgentKnowledgePanel } from "@/components/agents/agent-knowledge-panel";
import { AgentMemoryPanel } from "@/components/agents/agent-memory-panel";
import { AgentToolsPanel } from "@/components/agents/agent-tools-panel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiClientError, agentsApi } from "@/lib/api-client";
import type { Agent, AgentCreateInput } from "@/types/agent";

interface AgentDetailClientProps {
  agentId: string;
}

export function AgentDetailClient({ agentId }: AgentDetailClientProps) {
  const router = useRouter();
  const [agent, setAgent] = useState<Agent | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState(false);

  useEffect(() => {
    let active = true;
    agentsApi
      .get(agentId)
      .then((data) => {
        if (active) setAgent(data);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setLoadError(error instanceof ApiClientError ? error.message : "Agent not found.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [agentId, router]);

  async function handleUpdate(payload: AgentCreateInput) {
    setServerError(null);
    setSavedNotice(false);
    try {
      const updated = await agentsApi.update(agentId, payload);
      setAgent(updated);
      setSavedNotice(true);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setServerError(
        error instanceof ApiClientError ? error.message : "Failed to save changes."
      );
    }
  }

  async function handleDelete() {
    setServerError(null);
    try {
      await agentsApi.delete(agentId);
      router.push("/agents");
    } catch (error) {
      setServerError(
        error instanceof ApiClientError ? error.message : "Failed to delete agent."
      );
    }
  }

  if (loading) {
    return (
      <Card>
        <CardHeader className="space-y-2">
          <div className="h-5 w-48 animate-pulse rounded bg-muted" />
          <div className="h-3 w-72 animate-pulse rounded bg-muted" />
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="h-28 w-full animate-pulse rounded bg-muted" />
        </CardContent>
      </Card>
    );
  }

  if (loadError || !agent) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Agent unavailable</CardTitle>
          <CardDescription>{loadError ?? "This agent could not be found."}</CardDescription>
        </CardHeader>
        <CardContent>
          <Button asChild variant="outline" size="sm">
            <Link href="/agents">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Agents
            </Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <Button asChild variant="ghost" size="sm" className="-ml-2 mb-2 text-muted-foreground">
            <Link href="/agents">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Agents
            </Link>
          </Button>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
              {agent.name}
            </h1>
            <Badge variant={agent.is_active ? "accent" : "outline"}>
              {agent.is_active ? "Active" : "Inactive"}
            </Badge>
          </div>
          <p className="mt-1 font-mono text-[11px] text-muted-foreground">id: {agent.id}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button asChild size="sm">
            <Link href={`/agents/${agent.id}/playground`}>
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              Open Playground
            </Link>
          </Button>
          <AgentDeleteDialog agentName={agent.name} onConfirm={handleDelete} />
        </div>
      </div>

      {savedNotice ? (
        <div
          role="status"
          className="rounded-md border border-accent-brand/25 bg-accent-brand/10 px-3.5 py-2 text-xs text-accent-brand"
        >
          Changes saved.
        </div>
      ) : null}

      <AgentForm
        initialAgent={agent}
        submitLabel="Save changes"
        onSubmit={handleUpdate}
        serverError={serverError}
      />

      <AgentToolsPanel agentId={agent.id} />

      <AgentKnowledgePanel agentId={agent.id} />

      <AgentMemoryPanel agentId={agent.id} />
    </div>
  );
}
