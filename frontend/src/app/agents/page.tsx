import Link from "next/link";
import { Plus } from "lucide-react";

import { AgentListClient } from "@/components/agents/agent-list";
import { AppShell } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";

export default function AgentsPage() {
  return (
    <AppShell pageTitle="Agents">
      <div className="space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div className="space-y-1">
            <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
              Agents
            </h1>
            <p className="max-w-2xl text-sm text-muted-foreground">
              Create and configure reusable AI agent definitions. Execution and local LLM
              inference arrive in Sprint 3.
            </p>
          </div>
          <Button asChild size="sm" className="w-fit">
            <Link href="/agents/new">
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              New agent
            </Link>
          </Button>
        </div>

        <AgentListClient />
      </div>
    </AppShell>
  );
}
