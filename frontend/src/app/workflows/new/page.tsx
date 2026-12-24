import { AppShell } from "@/components/layout/app-shell";
import { NewWorkflowClient } from "@/components/workflows/new-workflow-client";

export default function NewWorkflowPage() {
  return (
    <AppShell pageTitle="New Workflow">
      <div className="mx-auto max-w-[1600px]">
        <NewWorkflowClient />
      </div>
    </AppShell>
  );
}
