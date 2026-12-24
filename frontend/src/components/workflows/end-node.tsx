"use client";

import { Handle, Position, type NodeProps } from "@xyflow/react";
import { Flag } from "lucide-react";

import {
  nodeContainerClass,
  NodeExecutionFooter,
} from "@/components/workflows/workflow-node";
import type { EditorNode } from "@/lib/workflows/types";

export function EndNode({ data, selected }: NodeProps<EditorNode>) {
  return (
    <div className={nodeContainerClass(selected, data.executionStatus, data.hasValidationError)}>
      <Handle
        type="target"
        position={Position.Left}
        className="!h-2.5 !w-2.5 !border-2 !border-background !bg-zinc-600"
        aria-label={`Connect into ${data.key}`}
      />
      <div className="flex items-center gap-2 border-b border-border px-3 py-2">
        <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-zinc-500/15 text-foreground">
          <Flag className="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs font-semibold text-foreground">{data.label || "End"}</p>
          <p className="font-mono text-[10px] text-muted-foreground">{data.key}</p>
        </div>
      </div>
      <div className="px-3 py-2 text-[11px] text-muted-foreground">
        {data.description || "Final workflow output"}
      </div>
      <NodeExecutionFooter
        status={data.executionStatus}
        durationMs={data.executionDurationMs}
      />
    </div>
  );
}
