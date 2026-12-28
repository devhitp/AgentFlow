"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ReactFlowProvider,
  useReactFlow,
  type Connection,
  type EdgeChangeset,
  type NodeChangeset,
} from "@xyflow/react";
import Link from "next/link";
import { Ban, Loader2, Play, RefreshCw, ShieldAlert } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { ExecutionNodeDetails } from "@/components/workflows/execution-node-details";
import { NodeConfigPanel } from "@/components/workflows/node-config-panel";
import { NodePalette } from "@/components/workflows/node-palette";
import { WorkflowCanvas } from "@/components/workflows/workflow-canvas";
import { formatDurationMs, WorkflowStatusBadge } from "@/components/workflows/workflow-status-badge";
import { WorkflowToolbar, type SaveState } from "@/components/workflows/workflow-toolbar";
import { WorkflowValidationPanel } from "@/components/workflows/workflow-validation-panel";
import { ApiClientError, workflowsApi } from "@/lib/api-client";
import {
  isTerminalExecutionStatus,
  mapExecutionToNodeStates,
  pollExecutionStatus,
} from "@/lib/workflows/execution";
import {
  createHistory,
  pushHistory,
  redoHistory,
  undoHistory,
  type EditorHistory,
} from "@/lib/workflows/history";
import {
  buildDefaultNode,
  buildEmptyStarterFlow,
  flowToWorkflow,
  formatEdgeLabel,
  workflowToFlow,
} from "@/lib/workflows/mapper";
import type {
  EditorEdge,
  EditorEdgeData,
  EditorNode,
  EditorNodeData,
  EditorNodeType,
} from "@/lib/workflows/types";
import { validateWorkflowGraph } from "@/lib/workflows/validation";
import type { Agent } from "@/types/agent";
import type { Workflow, WorkflowExecution } from "@/types/workflow";

interface WorkflowEditorProps {
  initialWorkflow?: Workflow | null;
  ownedAgents: Agent[];
  initialExecution?: WorkflowExecution | null;
  readOnly?: boolean;
  onSaved?: (workflow: Workflow) => void;
}

function WorkflowEditorInner({
  initialWorkflow,
  ownedAgents,
  initialExecution = null,
  readOnly = false,
  onSaved,
}: WorkflowEditorProps) {
  const router = useRouter();
  const { setCenter } = useReactFlow<EditorNode, EditorEdge>();

  const initialGraph = useMemo(
    () =>
      initialWorkflow
        ? workflowToFlow(initialWorkflow, ownedAgents)
        : buildEmptyStarterFlow(),
    [initialWorkflow, ownedAgents]
  );

  const [workflowId, setWorkflowId] = useState<string | undefined>(initialWorkflow?.id);
  const [workflowName, setWorkflowName] = useState(
    initialWorkflow?.name ?? "Untitled Workflow"
  );
  const [workflowDescription] = useState<string | null>(
    initialWorkflow?.description ?? null
  );
  const [isActive] = useState<boolean>(initialWorkflow?.is_active ?? true);

  const [history, setHistory] = useState<EditorHistory>(() => createHistory(initialGraph));
  const [nodes, setNodes] = useState<EditorNode[]>(initialGraph.nodes);
  const [edges, setEdges] = useState<EditorEdge[]>(initialGraph.edges);
  const [dirty, setDirty] = useState(!initialWorkflow);
  const [saving, setSaving] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [validatedOnce, setValidatedOnce] = useState(false);

  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [rightTab, setRightTab] = useState<"config" | "execution">(
    initialExecution ? "execution" : "config"
  );

  const [execution, setExecution] = useState<WorkflowExecution | null>(initialExecution);
  const [runDialogOpen, setRunDialogOpen] = useState(false);
  const [runMessage, setRunMessage] = useState("");
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [refreshingExec, setRefreshingExec] = useState(false);

  const dragDirtyRef = useRef(false);

  // Live pre-validation issues (computed deterministically from editor state).
  const validationIssues = useMemo(
    () => validateWorkflowGraph(nodes, edges, ownedAgents),
    [nodes, edges, ownedAgents]
  );
  const errorIssues = useMemo(
    () => validationIssues.filter((i) => i.severity === "error"),
    [validationIssues]
  );
  const errorNodeIds = useMemo(
    () => new Set(errorIssues.map((i) => i.nodeId).filter((x): x is string => Boolean(x))),
    [errorIssues]
  );
  const errorEdgeIds = useMemo(
    () => new Set(errorIssues.map((i) => i.edgeId).filter((x): x is string => Boolean(x))),
    [errorIssues]
  );

  // Map persisted execution steps onto visual nodes.
  const executionStates = useMemo(
    () => mapExecutionToNodeStates(execution, nodes, { isSubmitting: running }),
    [execution, nodes, running]
  );

  // Decorate nodes/edges with live validation and execution states without mutating saved state.
  const renderedNodes = useMemo<EditorNode[]>(
    () =>
      nodes.map((node) => {
        const execState = executionStates[node.id];
        return {
          ...node,
          selected: node.id === selectedNodeId,
          data: {
            ...node.data,
            executionStatus: execState?.status ?? "idle",
            executionDurationMs: execState?.durationMs ?? null,
            executionStep: execState?.step ?? null,
            hasValidationError: validatedOnce && errorNodeIds.has(node.id),
          },
        };
      }),
    [nodes, executionStates, selectedNodeId, validatedOnce, errorNodeIds]
  );

  const renderedEdges = useMemo<EditorEdge[]>(() => {
    const completedKeys = new Set(
      (execution?.steps ?? []).filter((s) => s.status === "succeeded").map((s) => s.node_key)
    );
    return edges.map((edge) => ({
      ...edge,
      selected: edge.id === selectedEdgeId,
      data: {
        ...(edge.data ?? { priority: 0 }),
        hasValidationError: validatedOnce && errorEdgeIds.has(edge.id),
        isActivePath:
          Boolean(execution) &&
          (completedKeys.has(edge.target) ||
            (edge.source === "start" && completedKeys.has(edge.target))),
      },
    }));
  }, [edges, execution, selectedEdgeId, validatedOnce, errorEdgeIds]);

  const commitSnapshot = useCallback((nextNodes: EditorNode[], nextEdges: EditorEdge[]) => {
    setNodes(nextNodes);
    setEdges(nextEdges);
    setHistory((prev) => pushHistory(prev, { nodes: nextNodes, edges: nextEdges }));
    setDirty(true);
    setSaveFailed(false);
    setServerError(null);
  }, []);

  const handleUndo = useCallback(() => {
    if (readOnly) return;
    setHistory((prev) => {
      const next = undoHistory(prev);
      setNodes(next.present.nodes);
      setEdges(next.present.edges);
      return next;
    });
    setDirty(true);
  }, [readOnly]);

  const handleRedo = useCallback(() => {
    if (readOnly) return;
    setHistory((prev) => {
      const next = redoHistory(prev);
      setNodes(next.present.nodes);
      setEdges(next.present.edges);
      return next;
    });
    setDirty(true);
  }, [readOnly]);

  // Warn before unloading with unsaved changes.
  useEffect(() => {
    if (!dirty || readOnly) return;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty, readOnly]);

  // Keyboard shortcuts for Undo/Redo.
  useEffect(() => {
    if (readOnly) return;
    const handler = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const isInput =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);
      if (isInput) return;

      const mod = event.metaKey || event.ctrlKey;
      if (mod && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) handleRedo();
        else handleUndo();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [handleRedo, handleUndo, readOnly]);

  // Poll active (queued/running/cancel_requested) executions; stop on terminal or awaiting_approval.
  useEffect(() => {
    if (
      !execution ||
      isTerminalExecutionStatus(execution.status) ||
      execution.status === "awaiting_approval"
    ) {
      return;
    }
    const controller = new AbortController();
    void pollExecutionStatus({
      executionId: execution.id,
      fetchExecution: (id) => workflowsApi.getExecution(id),
      onUpdate: (updated) => setExecution(updated),
      signal: controller.signal,
      intervalMs: 1500,
    });
    return () => controller.abort();
  }, [execution]);

  const handleNodesChange = useCallback(
    (changeset: NodeChangeset<EditorNode>) => {
      setNodes((prev) => {
        // Prevent deleting the required start node when editing.
        for (const node of prev) {
          if (node.data.nodeType === "start") {
            const nodeChanges = changeset.getForNode(node.id);
            if (nodeChanges.some((c) => c.type === "remove")) {
              changeset.removeForNode(node.id);
            }
          }
        }
        const rawList = changeset.toArray();
        const moved = rawList.some((c) => c.type === "position" && c.dragging);
        const removed = rawList.some((c) => c.type === "remove");
        const next = changeset.applyTo(prev);
        if (moved) dragDirtyRef.current = true;
        if (removed) {
          setDirty(true);
          setHistory((h) => pushHistory(h, { nodes: next, edges }));
        }
        return next;
      });
    },
    [edges]
  );

  const handleEdgesChange = useCallback(
    (changeset: EdgeChangeset<EditorEdge>) => {
      setEdges((prev) => {
        const removed = changeset.toArray().some((c) => c.type === "remove");
        const next = changeset.applyTo(prev);
        if (removed) {
          setDirty(true);
          setHistory((h) => pushHistory(h, { nodes, edges: next }));
        }
        return next;
      });
    },
    [nodes]
  );

  const handleNodeDragStop = useCallback(() => {
    if (!dragDirtyRef.current) return;
    dragDirtyRef.current = false;
    setDirty(true);
    setHistory((prev) => pushHistory(prev, { nodes, edges }));
  }, [nodes, edges]);

  const handleConnect = useCallback(
    (connection: Connection) => {
      if (!connection.source || !connection.target) return;
      const sourceNode = nodes.find((n) => n.id === connection.source);
      const isFromCondition = sourceNode?.data.nodeType === "condition";
      const existingOut = edges.filter((e) => e.source === connection.source);
      const edgeData: EditorEdgeData = {
        hasCondition: isFromCondition,
        field: isFromCondition ? sourceNode?.data.conditionField ?? "last_output" : undefined,
        operator: isFromCondition ? sourceNode?.data.conditionOperator ?? "contains" : undefined,
        value: isFromCondition ? sourceNode?.data.conditionValue ?? "" : null,
        isDefault: false,
        priority: existingOut.length,
      };
      edgeData.label = formatEdgeLabel(edgeData);
      const newEdge: EditorEdge = {
        id: `edge_${connection.source}__${connection.target}__${Date.now()}`,
        source: connection.source,
        target: connection.target,
        type: "smoothstep",
        label: edgeData.label || undefined,
        data: edgeData,
      };
      commitSnapshot(nodes, [...edges, newEdge]);
      setSelectedNodeId(null);
      setSelectedEdgeId(newEdge.id);
    },
    [commitSnapshot, edges, nodes]
  );

  const handleAddNode = useCallback(
    (type: EditorNodeType, position?: { x: number; y: number }) => {
      if (type === "start" && nodes.some((n) => n.data.nodeType === "start")) return;
      const offset = (nodes.length % 6) * 32;
      const pos = position ?? { x: 260 + offset, y: 120 + offset };
      const node = buildDefaultNode(type, pos, nodes);
      commitSnapshot([...nodes, node], edges);
      setSelectedEdgeId(null);
      setSelectedNodeId(node.id);
      setRightTab("config");
    },
    [commitSnapshot, edges, nodes]
  );

  const handleUpdateNode = useCallback(
    (nodeId: string, patch: Partial<EditorNodeData>) => {
      const nextNodes = nodes.map((n) =>
        n.id === nodeId ? { ...n, data: { ...n.data, ...patch } } : n
      );
      commitSnapshot(nextNodes, edges);
    },
    [commitSnapshot, edges, nodes]
  );

  const handleUpdateEdge = useCallback(
    (edgeId: string, patch: Partial<EditorEdgeData>) => {
      const nextEdges = edges.map((e) => {
        if (e.id !== edgeId) return e;
        const merged: EditorEdgeData = { ...(e.data ?? { priority: 0 }), ...patch };
        merged.label = formatEdgeLabel(merged);
        return { ...e, label: merged.label || undefined, data: merged };
      });
      commitSnapshot(nodes, nextEdges);
    },
    [commitSnapshot, edges, nodes]
  );

  const handleDeleteNode = useCallback(
    (nodeId: string) => {
      const target = nodes.find((n) => n.id === nodeId);
      if (!target || target.data.nodeType === "start") return;
      const nextNodes = nodes.filter((n) => n.id !== nodeId);
      const nextEdges = edges.filter((e) => e.source !== nodeId && e.target !== nodeId);
      commitSnapshot(nextNodes, nextEdges);
      setSelectedNodeId(null);
    },
    [commitSnapshot, edges, nodes]
  );

  const handleDeleteEdge = useCallback(
    (edgeId: string) => {
      const nextEdges = edges.filter((e) => e.id !== edgeId);
      commitSnapshot(nodes, nextEdges);
      setSelectedEdgeId(null);
    },
    [commitSnapshot, edges, nodes]
  );

  const handleFocusNode = useCallback(
    (nodeId: string) => {
      const target = nodes.find((n) => n.id === nodeId);
      if (!target) return;
      setSelectedEdgeId(null);
      setSelectedNodeId(target.id);
      void setCenter(target.position.x + 110, target.position.y + 50, {
        zoom: 1,
        duration: 300,
      });
    },
    [nodes, setCenter]
  );

  const saveWorkflow = useCallback(async (): Promise<Workflow | null> => {
    if (readOnly) return initialWorkflow ?? null;
    setValidatedOnce(true);
    setServerError(null);

    const trimmedName = workflowName.trim();
    if (!trimmedName) {
      setServerError("Workflow name cannot be empty.");
      setSaveFailed(true);
      return null;
    }

    if (errorIssues.length > 0) {
      setSaveFailed(true);
      return null;
    }

    const compiled = flowToWorkflow(nodes, edges);
    if (compiled.errors.length > 0) {
      setSaveFailed(true);
      return null;
    }

    setSaving(true);
    setSaveFailed(false);
    try {
      let saved: Workflow;
      if (workflowId) {
        saved = await workflowsApi.update(workflowId, {
          name: trimmedName,
          description: workflowDescription,
          is_active: isActive,
          nodes: compiled.nodes,
          edges: compiled.edges,
        });
      } else {
        saved = await workflowsApi.create({
          name: trimmedName,
          description: workflowDescription,
          is_active: isActive,
          nodes: compiled.nodes,
          edges: compiled.edges,
        });
        setWorkflowId(saved.id);
      }
      setDirty(false);
      setSaveFailed(false);
      onSaved?.(saved);
      return saved;
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return null;
      }
      setSaveFailed(true);
      setServerError(
        error instanceof ApiClientError ? error.message : "Failed to save workflow."
      );
      return null;
    } finally {
      setSaving(false);
    }
  }, [
    edges,
    errorIssues.length,
    initialWorkflow,
    isActive,
    nodes,
    onSaved,
    readOnly,
    router,
    workflowDescription,
    workflowId,
    workflowName,
  ]);

  const handleOpenExecute = useCallback(() => {
    setValidatedOnce(true);
    setRunError(null);
    if (!readOnly && errorIssues.length > 0) {
      return;
    }
    setRunDialogOpen(true);
  }, [errorIssues.length, readOnly]);

  const handleRunSubmit = useCallback(
    async (event: React.FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      const trimmed = runMessage.trim();
      if (!trimmed) {
        setRunError("Enter an input message before executing.");
        return;
      }

      setRunError(null);
      let activeId = workflowId;
      if (!readOnly && (dirty || !activeId)) {
        const saved = await saveWorkflow();
        if (!saved) {
          setRunError("Fix validation or save errors before executing.");
          return;
        }
        activeId = saved.id;
      }
      if (!activeId) return;

      setRunDialogOpen(false);
      setRunning(true);
      setExecution(null);
      setRightTab("execution");
      try {
        const result = await workflowsApi.run(activeId, trimmed);
        setExecution(result);
        setRunMessage("");
      } catch (error) {
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setServerError(
          error instanceof ApiClientError ? error.message : "Workflow execution failed."
        );
      } finally {
        setRunning(false);
      }
    },
    [dirty, readOnly, router, runMessage, saveWorkflow, workflowId]
  );

  const handleRefreshExecution = useCallback(async () => {
    if (!execution) return;
    setRefreshingExec(true);
    try {
      const latest = await workflowsApi.getExecution(execution.id);
      setExecution(latest);
    } catch {
      // Keep current snapshot on transient refresh failure.
    } finally {
      setRefreshingExec(false);
    }
  }, [execution]);

  const handleCancelExecution = useCallback(async () => {
    if (!execution) return;
    setRefreshingExec(true);
    try {
      const latest = await workflowsApi.cancelExecution(execution.id);
      setExecution(latest);
    } catch (error) {
      setServerError(
        error instanceof ApiClientError ? error.message : "Failed to cancel execution."
      );
    } finally {
      setRefreshingExec(false);
    }
  }, [execution]);

  const canCancelExecution = Boolean(
    execution &&
      (execution.status === "pending" ||
        execution.status === "queued" ||
        execution.status === "running" ||
        execution.status === "awaiting_approval")
  );

  const saveState: SaveState = saving
    ? "saving"
    : saveFailed
      ? "error"
      : dirty
        ? "dirty"
        : "saved";

  const selectedNode = renderedNodes.find((n) => n.id === selectedNodeId) ?? null;
  const selectedEdge = renderedEdges.find((e) => e.id === selectedEdgeId) ?? null;
  const selectedStep = selectedNode ? executionStates[selectedNode.id]?.step ?? null : null;

  const executionSummary = execution
    ? `${execution.status} · ${execution.completed_nodes}/${execution.total_nodes} nodes · ${formatDurationMs(execution.duration_ms)}`
    : running
      ? "Executing via LangGraph…"
      : null;

  return (
    <div className="relative flex h-[calc(100vh-7.5rem)] min-h-[620px] flex-col overflow-hidden rounded-lg border border-border bg-card shadow-sm">
      <WorkflowToolbar
        workflowId={workflowId}
        workflowName={workflowName}
        onNameChange={(name) => {
          setWorkflowName(name);
          setDirty(true);
          setSaveFailed(false);
        }}
        saveState={saveState}
        canUndo={history.past.length > 0}
        canRedo={history.future.length > 0}
        onUndo={handleUndo}
        onRedo={handleRedo}
        onValidate={() => setValidatedOnce(true)}
        onSave={() => void saveWorkflow()}
        onExecute={handleOpenExecute}
        errorCount={errorIssues.length}
        running={running}
        readOnly={readOnly}
      />

      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {!readOnly ? (
          <NodePalette
            hasStartNode={nodes.some((n) => n.data.nodeType === "start")}
            onAddNode={(type) => handleAddNode(type)}
            disabled={running}
          />
        ) : null}

        <WorkflowCanvas
          nodes={renderedNodes}
          edges={renderedEdges}
          onNodesChange={handleNodesChange}
          onEdgesChange={handleEdgesChange}
          onConnect={handleConnect}
          onDropNode={handleAddNode}
          onNodeDragStop={handleNodeDragStop}
          onSelectNode={(id) => {
            setSelectedNodeId(id);
            if (id && execution) setRightTab("execution");
            else if (id) setRightTab("config");
          }}
          onSelectEdge={(id) => {
            setSelectedEdgeId(id);
            if (id) setRightTab("config");
          }}
          readOnly={readOnly || running}
        />

        <aside className="flex w-full shrink-0 flex-col border-t border-border bg-card lg:w-80 lg:border-l lg:border-t-0">
          <div className="flex items-center justify-between border-b border-border px-2 py-1.5">
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setRightTab("config")}
                className={`rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                  rightTab === "config"
                    ? "bg-muted text-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Config
              </button>
              <button
                type="button"
                onClick={() => setRightTab("execution")}
                className={`rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                  rightTab === "execution"
                    ? "bg-muted text-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Execution
              </button>
            </div>
            {rightTab === "execution" && execution ? (
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                onClick={() => void handleRefreshExecution()}
                disabled={refreshingExec}
                aria-label="Refresh execution"
                title="Refresh execution details"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${refreshingExec ? "animate-spin" : ""}`}
                  aria-hidden="true"
                />
              </Button>
            ) : null}
          </div>

          <div className="flex-1 overflow-y-auto p-3.5">
            {rightTab === "execution" ? (
              selectedNode ? (
                <ExecutionNodeDetails
                  nodeKey={selectedNode.data.key}
                  nodeType={selectedNode.data.nodeType}
                  nodeLabel={selectedNode.data.label}
                  execution={execution}
                  step={selectedStep}
                />
              ) : execution ? (
                <div className="space-y-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-foreground">Run Summary</span>
                    <WorkflowStatusBadge status={execution.status} />
                  </div>
                  <p className="font-mono text-[10px] text-muted-foreground">
                    id: {execution.id}
                  </p>
                  {execution.checkpoint_thread_id ? (
                    <p className="font-mono text-[10px] text-muted-foreground">
                      thread: {execution.checkpoint_thread_id.slice(0, 8)}… · attempts:{" "}
                      {execution.attempt_count ?? 0}/{execution.max_attempts ?? 3}
                    </p>
                  ) : null}
                  <p className="text-muted-foreground">
                    Completed {execution.completed_nodes} of {execution.total_nodes} nodes in{" "}
                    {formatDurationMs(execution.duration_ms)}.
                  </p>
                  {execution.status === "awaiting_approval" ? (
                    <Button asChild size="sm" className="w-full">
                      <Link href="/approvals">
                        <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                        Review pending approval
                      </Link>
                    </Button>
                  ) : null}
                  {canCancelExecution ? (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="w-full"
                      disabled={refreshingExec}
                      onClick={() => void handleCancelExecution()}
                    >
                      <Ban className="h-3.5 w-3.5" aria-hidden="true" />
                      Cancel execution
                    </Button>
                  ) : null}
                  {execution.error_message ? (
                    <div className="rounded border border-red-500/30 bg-red-500/10 p-2.5 text-[11px] text-red-700 dark:text-red-300">
                      {execution.error_code ? `${execution.error_code}: ` : ""}
                      {execution.error_message}
                    </div>
                  ) : null}
                  {execution.output_json?.final_output ? (
                    <div className="space-y-1">
                      <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                        Final Output
                      </p>
                      <div className="max-h-60 overflow-auto whitespace-pre-wrap rounded border border-emerald-500/20 bg-background p-2.5 text-[11px] text-foreground">
                        {String(execution.output_json.final_output)}
                      </div>
                    </div>
                  ) : null}
                  <p className="text-[10px] text-muted-foreground">
                    Click any node on the canvas to inspect its input prompt, output, tools, and
                    RAG sources.
                  </p>
                </div>
              ) : (
                <div className="flex h-full flex-col items-center justify-center px-3 text-center text-xs text-muted-foreground">
                  <p className="font-medium text-foreground">No execution selected</p>
                  <p className="mt-1">
                    Click <strong>Execute</strong> to run this workflow via LangGraph, or open a
                    previous run from execution history.
                  </p>
                </div>
              )
            ) : (
              <NodeConfigPanel
                selectedNode={selectedNode}
                selectedEdge={selectedEdge}
                ownedAgents={ownedAgents}
                allNodes={nodes}
                onUpdateNode={handleUpdateNode}
                onUpdateEdge={handleUpdateEdge}
                onDeleteNode={handleDeleteNode}
                onDeleteEdge={handleDeleteEdge}
                readOnly={readOnly || running}
              />
            )}
          </div>
        </aside>
      </div>

      <WorkflowValidationPanel
        issues={validationIssues}
        serverError={serverError}
        executionSummary={executionSummary}
        onFocusNode={handleFocusNode}
      />

      <Dialog open={runDialogOpen} onOpenChange={setRunDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Execute Workflow</DialogTitle>
            <DialogDescription>
              Pending edits will be validated and saved before running through LangGraph on the
              backend.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleRunSubmit} className="space-y-3">
            <Textarea
              value={runMessage}
              onChange={(event) => setRunMessage(event.target.value)}
              placeholder="Enter the workflow input message ({{input.message}})…"
              rows={4}
              autoFocus
            />
            {runError ? (
              <p role="alert" className="text-xs text-red-600 dark:text-red-400">
                {runError}
              </p>
            ) : null}
            <p className="text-[10px] text-muted-foreground">
              Note: Executions are enqueued durably (HTTP 202) and processed asynchronously by the
              AgentFlow worker process. Ensure <code className="font-mono">python -m app.worker</code>{" "}
              is running.
            </p>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setRunDialogOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" size="sm" disabled={running}>
                {running ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    Running…
                  </>
                ) : (
                  <>
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                    Run
                  </>
                )}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export function WorkflowEditor(props: WorkflowEditorProps) {
  return (
    <ReactFlowProvider>
      <WorkflowEditorInner {...props} />
    </ReactFlowProvider>
  );
}
