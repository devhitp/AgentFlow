import { AppShell } from "@/components/layout/app-shell";
import { NewRunClient } from "@/components/evaluations/new-run-client";

export default function NewEvaluationRunPage() {
  return (
    <AppShell pageTitle="New Evaluation Run">
      <div className="mx-auto max-w-4xl">
        <NewRunClient />
      </div>
    </AppShell>
  );
}
