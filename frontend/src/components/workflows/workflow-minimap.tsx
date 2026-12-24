"use client";

import { MiniMap } from "@xyflow/react";

import type { EditorNode } from "@/lib/workflows/types";

export function WorkflowMinimap() {
  return (
    <MiniMap<EditorNode>
      pannable
      zoomable
      className="!rounded-md !border !border-border !bg-card/90 !shadow-sm"
      nodeColor={(node) => {
        if (node.data.executionStatus === "failed") return "#ef4444";
        if (node.data.executionStatus === "succeeded") return "#10b981";
        if (
          node.data.executionStatus === "running" ||
          node.data.executionStatus === "awaiting_approval"
        )
          return "#f59e0b";
        if (node.data.nodeType === "start") return "#10b981";
        if (node.data.nodeType === "approval") return "#0ea5e9";
        if (node.data.nodeType === "condition") return "#f59e0b";
        if (node.data.nodeType === "end") return "#71717a";
        return "#52525b";
      }}
      maskColor="rgba(0, 0, 0, 0.06)"
    />
  );
}
