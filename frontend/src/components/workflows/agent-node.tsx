"use client";

import { Handle, Position, type NodeProps } from "@xyflow/react";
import { Bot } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  nodeContainerClass,
  NodeExecutionFooter,
} from "@/components/workflows/workflow-node";
import type { EditorNode } from "@/lib/workflows/types";

export function AgentNode({ data, selected }: NodeProps<EditorNode>) {
  const isConfigured = Boolean(data.agentId);

  return (
    <div className={nodeContainerClass(selected, data.executionStatus, data.hasValidationError)}>
      <Handle
        type="target"
        position={Position.Left}
        className="!h-2.5 !w-2.5 !border-2 !border-background !bg-zinc-500"
        aria-label={`Connect into ${data.key}`}
      />
      <div className="flex items-center gap-2 border-b border-border px-3 py-2">
        <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-muted text-foreground">
          <Bot className="h-3.5 w-3.5" aria-hidden="true" />
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs font-semibold text-foreground">
            {data.label || data.agentName || data.key}
          </p>
          <p className="font-mono text-[10px] text-muted-foreground">{data.key}</p>
        </div>
        {data.agentIsActive === false ? (
          <Badge
            variant="outline"
            className="shrink-0 border-red-500/40 text-[9px] text-red-600 dark:text-red-400"
          >
            Inactive
          </Badge>
        ) : null}
      </div>
      <div className="space-y-1.5 px-3 py-2 text-[11px]">
        {isConfigured ? (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="truncate font-medium text-foreground">
              {data.agentName ?? "Assigned agent"}
            </span>
            {data.agentModel ? (
              <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[9px] text-muted-foreground">
                {data.agentModel}
              </span>
            ) : null}
          </div>
        ) : (
          <p className="text-amber-600 dark:text-amber-400">Select an active agent</p>
        )}
        {data.promptTemplate ? (
          <p className="line-clamp-2 rounded bg-muted/40 px-1.5 py-1 font-mono text-[10px] text-muted-foreground">
            {data.promptTemplate}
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
        className="!h-2.5 !w-2.5 !border-2 !border-background !bg-foreground/70"
        aria-label={`Connect from ${data.key}`}
      />
    </div>
  );
}
