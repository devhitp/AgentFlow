"use client";

import { useState } from "react";
import { Bot, Flag, GitBranch, Network, Play, Plus, Search, ShieldCheck } from "lucide-react";

import { Input } from "@/components/ui/input";
import type { EditorNodeType } from "@/lib/workflows/types";

export const NODE_DRAG_MIME = "application/agentflow-node-type";

interface PaletteItem {
  type: EditorNodeType;
  label: string;
  description: string;
  icon: typeof Play;
  iconClass: string;
}

const PALETTE_ITEMS: PaletteItem[] = [
  {
    type: "start",
    label: "Start",
    description: "Single entry point receiving workflow input.",
    icon: Play,
    iconClass: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400",
  },
  {
    type: "agent",
    label: "Agent",
    description: "Execute an owned active AI agent with tools & RAG.",
    icon: Bot,
    iconClass: "bg-muted text-foreground",
  },
  {
    type: "supervisor",
    label: "Supervisor",
    description: "Delegate sub-tasks across specialized worker agents.",
    icon: Network,
    iconClass: "bg-violet-500/15 text-violet-600 dark:text-violet-400",
  },
  {
    type: "approval",
    label: "Approval",
    description: "Checkpoint and pause execution for human approval.",
    icon: ShieldCheck,
    iconClass: "bg-sky-500/15 text-sky-600 dark:text-sky-400",
  },
  {
    type: "condition",
    label: "Condition",
    description: "Branch routes using deterministic backend DSL.",
    icon: GitBranch,
    iconClass: "bg-amber-500/15 text-amber-600 dark:text-amber-400",
  },
  {
    type: "end",
    label: "End",
    description: "Marks a terminal completion output node.",
    icon: Flag,
    iconClass: "bg-zinc-500/15 text-foreground",
  },
];

interface NodePaletteProps {
  hasStartNode: boolean;
  onAddNode: (type: EditorNodeType) => void;
  disabled?: boolean;
}

export function NodePalette({ hasStartNode, onAddNode, disabled }: NodePaletteProps) {
  const [query, setQuery] = useState("");
  const normalized = query.trim().toLowerCase();
  const filtered = PALETTE_ITEMS.filter(
    (item) =>
      !normalized ||
      item.label.toLowerCase().includes(normalized) ||
      item.description.toLowerCase().includes(normalized)
  );

  return (
    <aside className="flex w-full shrink-0 flex-col border-b border-border bg-card lg:w-64 lg:border-b-0 lg:border-r">
      <div className="space-y-2.5 border-b border-border p-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Nodes
          </h2>
          <span className="text-[10px] text-muted-foreground">Drag or click</span>
        </div>
        <div className="relative">
          <Search
            className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-muted-foreground"
            aria-hidden="true"
          />
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search nodes…"
            className="h-8 pl-8 text-xs"
            aria-label="Search node palette"
          />
        </div>
      </div>

      <div className="flex-1 space-y-2 overflow-y-auto p-3">
        {filtered.length === 0 ? (
          <p className="py-4 text-center text-xs text-muted-foreground">No matching nodes.</p>
        ) : (
          filtered.map((item) => {
            const Icon = item.icon;
            const isStartBlocked = item.type === "start" && hasStartNode;
            const isDisabled = Boolean(disabled || isStartBlocked);

            return (
              <div
                key={item.type}
                draggable={!isDisabled}
                onDragStart={(event) => {
                  if (isDisabled) {
                    event.preventDefault();
                    return;
                  }
                  event.dataTransfer.setData(NODE_DRAG_MIME, item.type);
                  event.dataTransfer.effectAllowed = "move";
                }}
                className={`group flex items-start gap-2.5 rounded-md border border-border bg-background p-2.5 transition-colors ${
                  isDisabled
                    ? "cursor-not-allowed opacity-50"
                    : "cursor-grab hover:border-foreground/30 active:cursor-grabbing"
                }`}
              >
                <div
                  className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-md ${item.iconClass}`}
                >
                  <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                </div>
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="flex items-center justify-between gap-1">
                    <span className="text-xs font-medium text-foreground">{item.label}</span>
                    <button
                      type="button"
                      disabled={isDisabled}
                      onClick={() => onAddNode(item.type)}
                      title={
                        isStartBlocked
                          ? "Only one start node is allowed"
                          : `Add ${item.label} node`
                      }
                      aria-label={`Add ${item.label} node`}
                      className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground disabled:pointer-events-none"
                    >
                      <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </div>
                  <p className="text-[10px] leading-snug text-muted-foreground">
                    {isStartBlocked ? "Start node already on canvas." : item.description}
                  </p>
                </div>
              </div>
            );
          })
        )}
      </div>

      <div className="border-t border-border p-3 text-[10px] leading-relaxed text-muted-foreground">
        <p className="font-medium text-foreground">Canvas tips</p>
        <p className="mt-1">
          Drag between handles to connect nodes. Select an edge to configure routing conditions.
          Press <kbd className="rounded border border-border bg-muted px-1">Del</kbd> to remove.
        </p>
      </div>
    </aside>
  );
}
