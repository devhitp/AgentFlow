import { AppShell } from "@/components/layout/app-shell";
import { CompareRunsClient } from "@/components/evaluations/compare-runs-client";

export default function CompareEvaluationRunsPage() {
  return (
    <AppShell pageTitle="Compare Runs">
      <div className="mx-auto max-w-6xl">
        <CompareRunsClient />
      </div>
    </AppShell>
  );
}
