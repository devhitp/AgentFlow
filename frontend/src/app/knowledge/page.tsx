import { AppShell } from "@/components/layout/app-shell";
import { KnowledgeListClient } from "@/components/knowledge/knowledge-list-client";

export default function KnowledgePage() {
  return (
    <AppShell pageTitle="Knowledge">
      <div className="mx-auto max-w-6xl">
        <KnowledgeListClient />
      </div>
    </AppShell>
  );
}
