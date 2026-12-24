import { NewAgentClient } from "@/components/agents/new-agent-client";
import { AppShell } from "@/components/layout/app-shell";

export default function NewAgentPage() {
  return (
    <AppShell pageTitle="New Agent">
      <div className="mx-auto max-w-3xl">
        <NewAgentClient />
      </div>
    </AppShell>
  );
}
