import { AppShell } from "@/components/layout/app-shell";
import { OperationsDashboardClient } from "@/components/operations/operations-dashboard-client";

export default function OperationsPage() {
  return (
    <AppShell pageTitle="Operations">
      <div className="mx-auto max-w-6xl">
        <OperationsDashboardClient />
      </div>
    </AppShell>
  );
}
