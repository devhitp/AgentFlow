import { AlertCircle, Ban, CheckCircle2, Clock, Loader2, ShieldAlert } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { WorkflowExecutionStatus } from "@/types/workflow";

export function WorkflowStatusBadge({ status }: { status: WorkflowExecutionStatus | string }) {
  if (status === "succeeded" || status === "approved") {
    return (
      <Badge variant="accent" className="text-[10px]">
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        {status === "approved" ? "Approved" : "Succeeded"}
      </Badge>
    );
  }
  if (status === "failed" || status === "rejected" || status === "expired") {
    return (
      <Badge
        variant="outline"
        className="border-red-500/30 bg-red-500/10 text-[10px] text-red-700 dark:text-red-300"
      >
        <AlertCircle className="h-3 w-3" aria-hidden="true" />
        {status === "rejected" ? "Rejected" : status === "expired" ? "Expired" : "Failed"}
      </Badge>
    );
  }
  if (status === "awaiting_approval") {
    return (
      <Badge
        variant="outline"
        className="border-amber-500/40 bg-amber-500/10 text-[10px] text-amber-700 dark:text-amber-300"
      >
        <ShieldAlert className="h-3 w-3" aria-hidden="true" />
        Awaiting Approval
      </Badge>
    );
  }
  if (status === "cancel_requested") {
    return (
      <Badge
        variant="outline"
        className="border-amber-500/40 bg-amber-500/10 text-[10px] text-amber-700 dark:text-amber-300"
      >
        <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
        Cancelling
      </Badge>
    );
  }
  if (status === "cancelled") {
    return (
      <Badge variant="outline" className="text-[10px] text-muted-foreground">
        <Ban className="h-3 w-3" aria-hidden="true" />
        Cancelled
      </Badge>
    );
  }
  if (status === "running") {
    return (
      <Badge variant="neutral" className="text-[10px]">
        <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
        Running
      </Badge>
    );
  }
  if (status === "queued") {
    return (
      <Badge variant="outline" className="text-[10px] text-foreground">
        <Clock className="h-3 w-3" aria-hidden="true" />
        Queued
      </Badge>
    );
  }
  return (
    <Badge variant="outline" className="text-[10px]">
      <Clock className="h-3 w-3" aria-hidden="true" />
      Pending
    </Badge>
  );
}

export function formatDurationMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
