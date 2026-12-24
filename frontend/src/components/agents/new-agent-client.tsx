"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft } from "lucide-react";

import { AgentForm } from "@/components/agents/agent-form";
import { Button } from "@/components/ui/button";
import { ApiClientError, agentsApi } from "@/lib/api-client";
import type { AgentCreateInput } from "@/types/agent";

export function NewAgentClient() {
  const router = useRouter();
  const [serverError, setServerError] = useState<string | null>(null);

  async function handleCreate(payload: AgentCreateInput) {
    setServerError(null);
    try {
      const created = await agentsApi.create(payload);
      router.push(`/agents/${created.id}`);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setServerError(
        error instanceof ApiClientError ? error.message : "Failed to create agent."
      );
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <Button asChild variant="ghost" size="sm" className="-ml-2 mb-2 text-muted-foreground">
          <Link href="/agents">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Agents
          </Link>
        </Button>
        <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
          New Agent
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Configure a reusable AI agent definition backed by your workspace registry.
        </p>
      </div>

      <AgentForm
        submitLabel="Create agent"
        onSubmit={handleCreate}
        onCancel={() => router.push("/agents")}
        serverError={serverError}
      />
    </div>
  );
}
