"use client";

import { AlertCircle, Ban, CheckCircle2, Loader2, ShieldAlert } from "lucide-react";

import type { VisualExecutionStatus } from "@/lib/workflows/types";

export function nodeContainerClass(
  selected: boolean | undefined,
  status: VisualExecutionStatus | undefined,
  hasError: boolean | undefined
): string {
  const base =
    "min-w-[210px] max-w-[260px] rounded-lg border bg-card text-card-foreground shadow-sm transition-all";
  if (hasError) {
    return `${base} border-red-500/70 ring-1 ring-red-500/30`;
  }
  if (status === "running") {
    return `${base} border-amber-500/70 ring-2 ring-amber-500/25`;
  }
  if (status === "awaiting_approval") {
    return `${base} border-amber-500 ring-2 ring-amber-500/30`;
  }
  if (status === "succeeded") {
    return `${base} border-emerald-500/60 ring-1 ring-emerald-500/20`;
  }
  if (status === "failed") {
    return `${base} border-red-500/70 ring-1 ring-red-500/25`;
  }
  if (status === "cancelled") {
    return `${base} border-border opacity-70`;
  }
  if (selected) {
    return `${base} border-foreground/60 ring-2 ring-foreground/15`;
  }
  return `${base} border-border hover:border-foreground/30`;
}

export function formatNodeDuration(ms: number | null | undefined): string | null {
  if (ms === null || ms === undefined) return null;
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

export function NodeExecutionFooter({
  status,
  durationMs,
}: {
  status?: VisualExecutionStatus;
  durationMs?: number | null;
}) {
  if (!status || status === "idle") return null;
  const durationLabel = formatNodeDuration(durationMs);

  return (
    <div className="flex items-center justify-between gap-2 border-t border-border px-3 py-1.5 text-[10px]">
      <span
        className={`inline-flex items-center gap-1 font-medium ${
          status === "running" || status === "awaiting_approval"
            ? "text-amber-600 dark:text-amber-400"
            : status === "succeeded"
              ? "text-emerald-600 dark:text-emerald-400"
              : status === "cancelled"
                ? "text-muted-foreground"
                : "text-red-600 dark:text-red-400"
        }`}
      >
        {status === "running" ? (
          <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
        ) : status === "awaiting_approval" ? (
          <ShieldAlert className="h-3 w-3" aria-hidden="true" />
        ) : status === "succeeded" ? (
          <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        ) : status === "cancelled" ? (
          <Ban className="h-3 w-3" aria-hidden="true" />
        ) : (
          <AlertCircle className="h-3 w-3" aria-hidden="true" />
        )}
        {status === "running"
          ? "Running"
          : status === "awaiting_approval"
            ? "Awaiting approval"
            : status === "succeeded"
              ? "Succeeded"
              : status === "cancelled"
                ? "Cancelled"
                : "Failed"}
      </span>
      {durationLabel ? (
        <span className="font-mono text-muted-foreground">{durationLabel}</span>
      ) : null}
    </div>
  );
}
