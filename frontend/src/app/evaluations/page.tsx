import { AppShell } from "@/components/layout/app-shell";
import { EvaluationsOverviewClient } from "@/components/evaluations/evaluations-overview-client";

export default function EvaluationsPage() {
  return (
    <AppShell pageTitle="Evaluations">
      <div className="mx-auto max-w-6xl">
        <EvaluationsOverviewClient />
      </div>
    </AppShell>
  );
}
