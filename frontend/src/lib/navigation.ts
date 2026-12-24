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
        status: "planned",
        plannedSprint: "S2",
      },
      {
        id: "workflows",
        label: "Workflows",
        href: "/workflows",
        icon: "workflow",
        status: "planned",
        plannedSprint: "S5",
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
        id: "runs",
        label: "Runs & Traces",
        href: "/runs",
        icon: "activity",
        status: "planned",
        plannedSprint: "S6",
      },
      {
        id: "evaluations",
        label: "Evaluations",
        href: "/evaluations",
        icon: "flask-conical",
        status: "planned",
        plannedSprint: "S9",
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
        status: "planned",
        plannedSprint: "S8",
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
    name: "FastAPI Service",
    detail: "Modular routes, Pydantic config, JSON errors, GET /health",
    state: "ready",
    stageLabel: "Sprint 0",
  },
  {
    id: "persistence",
    name: "PostgreSQL & pgvector",
    detail: "Relational storage and vector memory embeddings",
    state: "planned",
    stageLabel: "Sprint 1 & 8",
  },
  {
    id: "inference",
    name: "Ollama Runtime",
    detail: "Local LLM inference and model adapter layer",
    state: "planned",
    stageLabel: "Sprint 3",
  },
  {
    id: "orchestration",
    name: "LangGraph & Workers",
    detail: "Stateful multi-agent execution via Redis and Celery",
    state: "planned",
    stageLabel: "Sprint 5 & 6",
  },
];
