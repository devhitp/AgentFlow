import { AppShell } from "@/components/layout/app-shell";
import { GovernanceClient } from "@/components/governance/governance-client";

export default function GovernancePage() {
  return (
    <AppShell pageTitle="Governance">
      <GovernanceClient />
    </AppShell>
  );
}
