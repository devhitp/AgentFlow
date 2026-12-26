"use client";

import "@xyflow/react/dist/style.css";

import { useCallback, useRef } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  MarkerType,
  ReactFlow,
  useReactFlow,
  type Connection,
  type EdgeChangeset,
  type NodeChangeset,
  type NodeTypes,
} from "@xyflow/react";

import { AgentNode } from "@/components/workflows/agent-node";
import { ApprovalNode } from "@/components/workflows/approval-node";
import { ConditionNode } from "@/components/workflows/condition-node";
import { EndNode } from "@/components/workflows/end-node";
import { NODE_DRAG_MIME } from "@/components/workflows/node-palette";
import { StartNode } from "@/components/workflows/start-node";
import { SupervisorNode } from "@/components/workflows/supervisor-node";
import { WorkflowMinimap } from "@/components/workflows/workflow-minimap";
import type { EditorEdge, EditorNode, EditorNodeType } from "@/lib/workflows/types";

const nodeTypes: NodeTypes = {
  start: StartNode,
  agent: AgentNode,
  approval: ApprovalNode,
  supervisor: SupervisorNode,
  condition: ConditionNode,
  end: EndNode,
};

interface WorkflowCanvasProps {
  nodes: EditorNode[];
  edges: EditorEdge[];
  onNodesChange: (changes: NodeChangeset<EditorNode>) => void;
  onEdgesChange: (changes: EdgeChangeset<EditorEdge>) => void;
  onConnect: (connection: Connection) => void;
  onDropNode: (type: EditorNodeType, position: { x: number; y: number }) => void;
  onNodeDragStop: () => void;
  onSelectNode: (nodeId: string | null) => void;
  onSelectEdge: (edgeId: string | null) => void;
  readOnly?: boolean;
}

export function WorkflowCanvas({
  nodes,
  edges,
  onNodesChange,
  onEdgesChange,
  onConnect,
  onDropNode,
  onNodeDragStop,
  onSelectNode,
  onSelectEdge,
  readOnly,
}: WorkflowCanvasProps) {
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const { screenToFlowPosition } = useReactFlow<EditorNode, EditorEdge>();

  const isValidConnection = useCallback(
    (connection: Connection | EditorEdge) => {
      if (!connection.source || !connection.target) return false;
      // Prevent self-loops at connection time.
      if (connection.source === connection.target) return false;
      // Prevent duplicate edge between the same pair.
      const duplicate = edges.some(
        (e) => e.source === connection.source && e.target === connection.target
      );
      if (duplicate) return false;
      // Disallow connecting into a start node or out of an end node.
      const sourceNode = nodes.find((n) => n.id === connection.source);
      const targetNode = nodes.find((n) => n.id === connection.target);
      if (sourceNode?.data.nodeType === "end") return false;
      if (targetNode?.data.nodeType === "start") return false;
      return true;
    },
    [edges, nodes]
  );

  const handleDragOver = useCallback(
    (event: React.DragEvent<HTMLDivElement>) => {
      if (readOnly) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
    },
    [readOnly]
  );

  const handleDrop = useCallback(
    (event: React.DragEvent<HTMLDivElement>) => {
      if (readOnly) return;
      event.preventDefault();
      const rawType = event.dataTransfer.getData(NODE_DRAG_MIME) as EditorNodeType | "";
      if (!rawType) return;
      const position = screenToFlowPosition({ x: event.clientX, y: event.clientY });
      onDropNode(rawType, position);
    },
    [onDropNode, readOnly, screenToFlowPosition]
  );

  const styledEdges: EditorEdge[] = edges.map((edge) => {
    const isDefault = Boolean(edge.data?.isDefault);
    const hasCond = Boolean(edge.data?.hasCondition && !isDefault);
    const color = edge.data?.hasValidationError
      ? "#ef4444"
      : edge.data?.isActivePath
        ? "#10b981"
        : hasCond
          ? "#d97706"
          : "#71717a";
    return {
      ...edge,
      type: "smoothstep",
      animated: Boolean(edge.data?.isActivePath),
      style: { stroke: color, strokeWidth: edge.selected ? 2.5 : 1.75 },
      markerEnd: { type: MarkerType.ArrowClosed, color, width: 16, height: 16 },
      labelStyle: { fontSize: 10, fontFamily: "ui-monospace, monospace", fill: "currentColor" },
      labelBgStyle: { fill: "var(--card, #ffffff)", fillOpacity: 0.9 },
      labelBgPadding: [6, 3] as [number, number],
      labelBgBorderRadius: 4,
    };
  });

  return (
    <div
      ref={wrapperRef}
      className="relative h-full min-h-[440px] w-full flex-1 bg-muted/20"
      onDragOver={handleDragOver}
      onDrop={handleDrop}
    >
      <ReactFlow<EditorNode, EditorEdge>
        nodes={nodes}
        edges={styledEdges}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onConnect={readOnly ? undefined : onConnect}
        onNodeDragStop={readOnly ? undefined : onNodeDragStop}
        onNodeClick={(_event, node) => {
          onSelectEdge(null);
          onSelectNode(node.id);
        }}
        onEdgeClick={(_event, edge) => {
          onSelectNode(null);
          onSelectEdge(edge.id);
        }}
        onPaneClick={() => {
          onSelectNode(null);
          onSelectEdge(null);
        }}
        isValidConnection={isValidConnection}
        nodesDraggable={!readOnly}
        nodesConnectable={!readOnly}
        elementsSelectable
        deleteKeyCode={readOnly ? null : ["Backspace", "Delete"]}
        fitView
        fitViewOptions={{ padding: 0.25, maxZoom: 1.15 }}
        proOptions={{ hideAttribution: true }}
      >
        <Background variant={BackgroundVariant.Dots} gap={18} size={1} color="rgba(113,113,122,0.28)" />
        <Controls className="!rounded-md !border !border-border !bg-card !shadow-sm" />
        <WorkflowMinimap />
      </ReactFlow>

      {nodes.length === 0 ? (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-6 text-center">
          <div className="rounded-lg border border-dashed border-border bg-card/90 px-6 py-5 shadow-sm">
            <p className="text-sm font-medium text-foreground">Empty canvas</p>
            <p className="mt-1 text-xs text-muted-foreground">
              Drag Start, Agent, Condition, or End nodes from the left palette to begin.
            </p>
          </div>
        </div>
      ) : null}
    </div>
  );
}
