import type { NavSection, ReadinessItem } from "@/types/navigation";

export const NAVIGATION_SECTIONS: NavSection[] = [
  {
    id: "workspace",
    label: "Workspace",
    items: [
      {
        id: "overview",
        label: "Overview",
        href: "/",
        icon: "layout-dashboard",
        status: "active",
      },
      {
        id: "agents",
        label: "Agents",
        href: "/agents",
        icon: "bot",
        status: "active",
      },
      {
        id: "workflows",
        label: "Workflows",
        href: "/workflows",
        icon: "workflow",
        status: "active",
      },
      {
        id: "approvals",
        label: "Approvals",
        href: "/approvals",
        icon: "shield-check",
        status: "active",
      },
      {
        id: "tools",
        label: "Tools",
        href: "/tools",
        icon: "wrench",
        status: "planned",
        plannedSprint: "S4",
      },
    ],
  },
  {
    id: "observability",
    label: "Observability",
    items: [
      {
        id: "operations",
        label: "Operations",
        href: "/operations",
        icon: "activity",
        status: "active",
      },
      {
        id: "evaluations",
        label: "Evaluations",
        href: "/evaluations",
        icon: "flask-conical",
        status: "active",
      },
    ],
  },
  {
    id: "system",
    label: "System",
    items: [
      {
        id: "knowledge",
        label: "Knowledge Base",
        href: "/knowledge",
        icon: "database",
        status: "active",
      },
      {
        id: "governance",
        label: "Governance",
        href: "/governance",
        icon: "building-2",
        status: "active",
      },
      {
        id: "settings",
        label: "Settings",
        href: "/settings",
        icon: "settings",
        status: "planned",
        plannedSprint: "S10",
      },
    ],
  },
];

export const PLATFORM_READINESS_ITEMS: ReadinessItem[] = [
  {
    id: "frontend-shell",
    name: "Web Console",
    detail: "Next.js App Router shell, Tailwind CSS, shadcn/ui tokens",
    state: "ready",
    stageLabel: "Sprint 0",
  },
  {
    id: "backend-api",
    name: "FastAPI & Auth",
    detail: "SQLAlchemy async, Alembic, Argon2id, JWT, HttpOnly BFF session",
    state: "ready",
    stageLabel: "Sprint 1",
  },
  {
    id: "agent-registry",
    name: "Agent Registry",
    detail: "Authenticated owner-scoped CRUD & provider config",
    state: "ready",
    stageLabel: "Sprint 2",
  },
  {
    id: "inference",
    name: "Ollama & Tools",
    detail: "Local LLM execution, bounded tool calling, Playground & history",
    state: "ready",
    stageLabel: "Sprint 3 & 4",
  },
  {
    id: "orchestration",
    name: "LangGraph Engine",
    detail: "Stateful DAG workflows, conditional routing & step persistence",
    state: "ready",
    stageLabel: "Sprint 5",
  },
  {
    id: "evaluations",
    name: "Evaluation & Benchmarking",
    detail: "Isolated agent evaluations, deterministic & judge scoring, regression diffs",
    state: "ready",
    stageLabel: "Sprint 10",
  },
];
