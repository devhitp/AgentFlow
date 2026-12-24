import { Bot, FlaskConical, Workflow } from "lucide-react";

import { FoundationStatusPanel } from "@/components/dashboard/foundation-status-panel";
import { OverviewHeader } from "@/components/dashboard/overview-header";
import { RecentActivityPanel } from "@/components/dashboard/recent-activity-panel";
import { SummaryCard } from "@/components/dashboard/summary-card";
import { AppShell } from "@/components/layout/app-shell";
import type { SummaryCardData } from "@/types/navigation";

const SUMMARY_PLACEHOLDERS: SummaryCardData[] = [
  {
    id: "agents",
    title: "Agents",
    value: "—",
    statusLabel: "Sprint 2",
    description:
      "No agent registry connected yet. Agent configuration and versioning will be added in Sprint 2.",
    icon: Bot,
  },
  {
    id: "workflows",
    title: "Workflows",
    value: "—",
    statusLabel: "Sprint 5",
    description:
      "No orchestration graphs defined yet. LangGraph-backed multi-agent workflows arrive in Sprint 5.",
    icon: Workflow,
  },
  {
    id: "evaluations",
    title: "Evaluations",
    value: "—",
    statusLabel: "Sprint 9",
    description:
      "No evaluation suites configured yet. Automated benchmarking and run comparisons arrive in Sprint 9.",
    icon: FlaskConical,
  },
];

export default function OverviewPage() {
  return (
    <AppShell pageTitle="Overview">
      <div className="space-y-6">
        <OverviewHeader
          title="Overview"
          description="Workspace foundation for AgentFlow. Core services are scaffolded and ready for incremental feature sprints."
          statusLabel="Sprint 0 · Project Foundation"
        />

        <section
          aria-label="Platform summary placeholders"
          className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
        >
          {SUMMARY_PLACEHOLDERS.map((item) => (
            <SummaryCard key={item.id} item={item} />
          ))}
        </section>

        <section
          aria-label="Activity and foundation readiness"
          className="grid gap-4 lg:grid-cols-5"
        >
          <div className="lg:col-span-3">
            <RecentActivityPanel />
          </div>
          <div className="lg:col-span-2">
            <FoundationStatusPanel />
          </div>
        </section>
      </div>
    </AppShell>
  );
}
