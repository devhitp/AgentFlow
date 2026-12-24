"use client";

import { Handle, Position, type NodeProps } from "@xyflow/react";
import { ShieldCheck } from "lucide-react";

import {
  nodeContainerClass,
  NodeExecutionFooter,
} from "@/components/workflows/workflow-node";
import type { EditorNode } from "@/lib/workflows/types";

export function ApprovalNode({ data, selected }: NodeProps<EditorNode>) {
  return (
    <div className={nodeContainerClass(selected, data.executionStatus, data.hasValidationError)}>
      <Handle
        type="target"
        position={Position.Left}
        className="!h-2.5 !w-2.5 !border-2 !border-background !bg-zinc-500"
        aria-label={`Connect into ${data.key}`}
      />
      <div className="flex items-center gap-2 border-b border-border px-3 py-2">
        <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-sky-500/15 text-sky-600 dark:text-sky-400">
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs font-semibold text-foreground">
            {data.label || "Approval"}
          </p>
          <p className="font-mono text-[10px] text-muted-foreground">{data.key}</p>
        </div>
      </div>
      <div className="space-y-1 px-3 py-2 text-[11px] text-muted-foreground">
        <p className="line-clamp-2">
          {data.instructions || data.description || "Pauses execution for human approval"}
        </p>
        {data.timeoutSeconds ? (
          <p className="font-mono text-[9px] text-muted-foreground">
            timeout: {data.timeoutSeconds}s
          </p>
        ) : null}
      </div>
      <NodeExecutionFooter
        status={data.executionStatus}
        durationMs={data.executionDurationMs}
      />
      <Handle
        type="source"
        position={Position.Right}
        className="!h-2.5 !w-2.5 !border-2 !border-background !bg-sky-500"
        aria-label={`Connect from ${data.key}`}
      />
    </div>
  );
}
