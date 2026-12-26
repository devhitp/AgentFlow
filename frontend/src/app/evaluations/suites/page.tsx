import { AppShell } from "@/components/layout/app-shell";
import { SuitesClient } from "@/components/evaluations/suites-client";

export default function EvaluationSuitesPage() {
  return (
    <AppShell pageTitle="Evaluation Suites">
      <div className="mx-auto max-w-6xl">
        <SuitesClient />
      </div>
    </AppShell>
  );
}
