import { Bot, FlaskConical, Workflow } from "lucide-react";

import { FoundationStatusPanel } from "@/components/dashboard/foundation-status-panel";
import { OverviewHeader } from "@/components/dashboard/overview-header";
import { RecentActivityPanel } from "@/components/dashboard/recent-activity-panel";
import { SummaryCard } from "@/components/dashboard/summary-card";
import { AppShell } from "@/components/layout/app-shell";
import type { SummaryCardData } from "@/types/navigation";

const SUMMARY_CARDS: SummaryCardData[] = [
  {
    id: "agents",
    title: "Agents",
    value: "—",
    statusLabel: "Ready",
    description:
      "Agent registry with owner-scoped CRUD, Ollama provider config, and execution history.",
    icon: Bot,
  },
  {
    id: "workflows",
    title: "Workflows",
    value: "—",
    statusLabel: "Ready",
    description:
      "LangGraph-backed multi-agent workflows with conditional routing, parallel fan-out, and approvals.",
    icon: Workflow,
  },
  {
    id: "evaluations",
    title: "Evaluations",
    value: "—",
    statusLabel: "Ready",
    description:
      "Automated benchmarking with 12 deterministic evaluators, LLM judge, and regression comparisons.",
    icon: FlaskConical,
  },
];

export default function OverviewPage() {
  return (
    <AppShell pageTitle="Overview">
      <div className="space-y-6">
        <OverviewHeader
          title="Overview"
          description="AgentFlow V1.0.0 — AI agent management and orchestration platform. Create, configure, execute, and evaluate intelligent agents and multi-agent workflows."
          statusLabel="V1.0.0 · Released"
        />

        <section
          aria-label="Platform summary"
          className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
        >
          {SUMMARY_CARDS.map((item) => (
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
