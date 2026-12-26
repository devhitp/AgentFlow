import type { ComponentType } from "react";

export type NavIconName =
  | "layout-dashboard"
  | "bot"
  | "workflow"
  | "shield-check"
  | "wrench"
  | "activity"
  | "flask-conical"
  | "database"
  | "building-2"
  | "settings";

export interface NavItem {
  id: string;
  label: string;
  href: string;
  icon: NavIconName;
  status: "active" | "planned";
  plannedSprint?: string;
}

export interface NavSection {
  id: string;
  label: string;
  items: NavItem[];
}

export interface SummaryCardData {
  id: string;
  title: string;
  value: string;
  description: string;
  statusLabel: string;
  icon: ComponentType<{ className?: string }>;
}

export interface ReadinessItem {
  id: string;
  name: string;
  detail: string;
  state: "ready" | "planned";
  stageLabel: string;
}
