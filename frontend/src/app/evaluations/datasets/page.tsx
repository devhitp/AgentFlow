import { AppShell } from "@/components/layout/app-shell";
import { DatasetsClient } from "@/components/evaluations/datasets-client";

export default function EvaluationDatasetsPage() {
  return (
    <AppShell pageTitle="Evaluation Datasets">
      <div className="mx-auto max-w-6xl">
        <DatasetsClient />
      </div>
    </AppShell>
  );
}
