"use client";

import { Handle, Position, type NodeProps } from "@xyflow/react";
import { GitBranch } from "lucide-react";

import { nodeContainerClass } from "@/components/workflows/workflow-node";
import type { EditorNode } from "@/lib/workflows/types";

export function ConditionNode({ data, selected }: NodeProps<EditorNode>) {
  const op = data.conditionOperator ?? "contains";
  const field = data.conditionField ?? "last_output";
  const val = op === "not_empty" ? "" : ` "${data.conditionValue ?? ""}"`;

  return (
    <div className={nodeContainerClass(selected, data.executionStatus, data.hasValidationError)}>
      <Handle
        type="target"
        position={Position.Left}
        className="!h-2.5 !w-2.5 !border-2 !border-background !bg-zinc-500"
        aria-label={`Connect into ${data.key}`}
      />
      <div className="flex items-center gap-2 border-b border-border px-3 py-2">
        <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-amber-500/15 text-amber-600 dark:text-amber-400">
          <GitBranch className="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs font-semibold text-foreground">
            {data.label || "Condition"}
          </p>
          <p className="font-mono text-[10px] text-muted-foreground">{data.key}</p>
        </div>
      </div>
      <div className="space-y-1 px-3 py-2 text-[10px] text-muted-foreground">
        <p className="truncate font-mono text-foreground">
          {field} {op}
          {val}
        </p>
        <p className="text-[10px]">Compiles outgoing branches into edge rules</p>
      </div>
      <Handle
        type="source"
        position={Position.Right}
        className="!h-2.5 !w-2.5 !border-2 !border-background !bg-amber-500"
        aria-label={`Connect from ${data.key}`}
      />
    </div>
  );
}
