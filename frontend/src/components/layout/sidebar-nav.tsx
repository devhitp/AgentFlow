"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  Bot,
  Building2,
  Database,
  FlaskConical,
  LayoutDashboard,
  Settings,
  ShieldCheck,
  Workflow,
  Wrench,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { APP_CONFIG } from "@/lib/config";
import { NAVIGATION_SECTIONS } from "@/lib/navigation";
import { cn } from "@/lib/utils";
import type { NavIconName } from "@/types/navigation";

import { BrandMark } from "./brand-mark";

const NAV_ICONS: Record<NavIconName, typeof LayoutDashboard> = {
  "layout-dashboard": LayoutDashboard,
  bot: Bot,
  workflow: Workflow,
  "shield-check": ShieldCheck,
  wrench: Wrench,
  activity: Activity,
  "flask-conical": FlaskConical,
  database: Database,
  "building-2": Building2,
  settings: Settings,
};

interface SidebarNavProps {
  onNavigate?: () => void;
}

export function SidebarNav({ onNavigate }: SidebarNavProps) {
  const pathname = usePathname();

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center gap-2.5 border-b border-border px-4">
        <BrandMark />
        <div className="flex min-w-0 flex-col">
          <span className="truncate text-sm font-semibold tracking-tight text-foreground">
            {APP_CONFIG.name}
          </span>
          <span className="truncate text-[11px] leading-tight text-muted-foreground">
            Control Plane
          </span>
        </div>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4" aria-label="Primary navigation">
        <div className="space-y-6">
          {NAVIGATION_SECTIONS.map((section) => (
            <div key={section.id} className="space-y-1">
              <p className="px-2 pb-1 text-[11px] font-medium uppercase tracking-wider text-muted-foreground/80">
                {section.label}
              </p>
              <ul className="space-y-0.5">
                {section.items.map((item) => {
                  const Icon = NAV_ICONS[item.icon];
                  const isAvailable = item.status === "active";
                  const isCurrent =
                    item.href === "/"
                      ? pathname === "/"
                      : pathname === item.href || pathname.startsWith(`${item.href}/`);

                  if (isAvailable) {
                    return (
                      <li key={item.id}>
                        <Link
                          href={item.href}
                          onClick={onNavigate}
                          aria-current={isCurrent ? "page" : undefined}
                          className={cn(
                            "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors",
                            isCurrent
                              ? "bg-accent font-medium text-accent-foreground"
                              : "text-muted-foreground hover:bg-accent/60 hover:text-foreground"
                          )}
                        >
                          <Icon
                            className={cn(
                              "h-4 w-4 shrink-0",
                              isCurrent ? "text-foreground" : "text-muted-foreground"
                            )}
                          />
                          <span className="truncate">{item.label}</span>
                        </Link>
                      </li>
                    );
                  }

                  return (
                    <li key={item.id}>
                      <span
                        aria-disabled="true"
                        title={`Planned for ${item.plannedSprint ?? "a future sprint"}`}
                        className="flex cursor-not-allowed items-center justify-between gap-2 rounded-md px-2.5 py-2 text-sm text-muted-foreground/75"
                      >
                        <span className="flex min-w-0 items-center gap-2.5">
                          <Icon className="h-4 w-4 shrink-0 text-muted-foreground/60" />
                          <span className="truncate">{item.label}</span>
                        </span>
                        {item.plannedSprint ? (
                          <span className="shrink-0 font-mono text-[10px] font-medium text-muted-foreground/70">
                            {item.plannedSprint}
                          </span>
                        ) : null}
                      </span>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </div>
      </nav>

      <div className="border-t border-border p-3">
        <div className="flex items-center justify-between rounded-md border border-border bg-muted/40 px-3 py-2">
          <div className="min-w-0">
            <p className="truncate text-xs font-medium text-foreground">
              {APP_CONFIG.sprintLabel}
            </p>
            <p className="truncate font-mono text-[11px] text-muted-foreground">
              v{APP_CONFIG.version}
            </p>
          </div>
          <Badge variant="neutral" className="text-[11px]">
            Registry
          </Badge>
        </div>
      </div>
    </div>
  );
}
