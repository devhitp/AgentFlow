"use client";

import { Badge } from "@/components/ui/badge";
import { classifyEvalStatusTone, type EvalStatusTone } from "@/lib/evaluations";

export function EvalStatusBadge({ status, label }: { status: string; label?: string }) {
  const tone: EvalStatusTone = classifyEvalStatusTone(status);
  const text = label ?? status.replaceAll("_", " ");
  if (tone === "ok") {
    return (
      <Badge variant="accent" className="text-[10px] capitalize">
        {text}
      </Badge>
    );
  }
  if (tone === "error") {
    return (
      <Badge
        variant="outline"
        className="border-red-500/40 bg-red-500/10 text-[10px] text-red-700 capitalize dark:text-red-300"
      >
        {text}
      </Badge>
    );
  }
  if (tone === "warn") {
    return (
      <Badge
        variant="outline"
        className="border-amber-500/40 bg-amber-500/10 text-[10px] text-amber-700 capitalize dark:text-amber-300"
      >
        {text}
      </Badge>
    );
  }
  if (tone === "info") {
    return (
      <Badge
        variant="outline"
        className="border-blue-500/40 bg-blue-500/10 text-[10px] text-blue-700 capitalize dark:text-blue-300"
      >
        {text}
      </Badge>
    );
  }
  return (
    <Badge variant="outline" className="text-[10px] text-muted-foreground capitalize">
      {text}
    </Badge>
  );
}
