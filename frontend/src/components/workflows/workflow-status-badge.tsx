import { AlertCircle, Ban, CheckCircle2, Clock, Loader2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import type { WorkflowExecutionStatus } from "@/types/workflow";

export function WorkflowStatusBadge({ status }: { status: WorkflowExecutionStatus | string }) {
  if (status === "succeeded") {
    return (
      <Badge variant="accent" className="text-[10px]">
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        Succeeded
      </Badge>
    );
  }
  if (status === "failed") {
    return (
      <Badge
        variant="outline"
        className="border-red-500/30 bg-red-500/10 text-[10px] text-red-700 dark:text-red-300"
      >
        <AlertCircle className="h-3 w-3" aria-hidden="true" />
        Failed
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
