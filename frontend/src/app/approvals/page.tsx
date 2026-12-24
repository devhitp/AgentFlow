import { AppShell } from "@/components/layout/app-shell";
import { ApprovalsInboxClient } from "@/components/approvals/approvals-inbox-client";

export default function ApprovalsPage() {
  return (
    <AppShell pageTitle="Approvals">
      <div className="mx-auto max-w-5xl">
        <ApprovalsInboxClient />
      </div>
    </AppShell>
  );
}
