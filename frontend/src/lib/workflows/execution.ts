import type { WorkflowExecution, WorkflowExecutionStatus } from "@/types/workflow";

import {
  TERMINAL_EXECUTION_STATUSES,
  type EditorNode,
  type NodeExecutionState,
  type VisualExecutionStatus,
} from "./types.ts";

export function isTerminalExecutionStatus(status: WorkflowExecutionStatus): boolean {
  return TERMINAL_EXECUTION_STATUSES.has(status);
}

/**
 * Maps persisted backend workflow execution & step records onto visual editor nodes.
 * Uses only real backend statuses: idle, running, succeeded, failed.
 */
export function mapExecutionToNodeStates(
  execution: WorkflowExecution | null,
  nodes: readonly EditorNode[],
  options: { isSubmitting?: boolean } = {}
): Record<string, NodeExecutionState> {
  const states: Record<string, NodeExecutionState> = {};
  for (const node of nodes) {
    states[node.id] = { status: "idle", durationMs: null, step: null };
  }

  if (!execution) {
    if (options.isSubmitting) {
      for (const node of nodes) {
        if (node.data.nodeType === "start") {
          states[node.id] = { status: "succeeded", durationMs: null, step: null };
        } else if (node.data.nodeType === "agent") {
          states[node.id] = { status: "running", durationMs: null, step: null };
        }
      }
    }
    return states;
  }

  const stepsByKey = new Map(execution.steps.map((s) => [s.node_key, s]));
  for (const node of nodes) {
    if (node.data.nodeType === "start") {
      states[node.id] = {
        status: execution.status === "pending" ? "idle" : "succeeded",
        durationMs: null,
        step: null,
      };
      continue;
    }
    if (node.data.nodeType === "end") {
      states[node.id] = {
        status: execution.status === "succeeded" ? "succeeded" : "idle",
        durationMs: null,
        step: null,
      };
      continue;
    }
    if (node.data.nodeType === "condition") {
      states[node.id] = { status: "idle", durationMs: null, step: null };
      continue;
    }

    const step = stepsByKey.get(node.data.key);
    if (step) {
      let visual: VisualExecutionStatus = "idle";
      if (step.status === "succeeded") visual = "succeeded";
      else if (step.status === "failed") visual = "failed";
      else if (step.status === "awaiting_approval") visual = "awaiting_approval";
      else if (step.status === "cancelled") visual = "cancelled";
      else if (step.status === "running") visual = "running";
      states[node.id] = {
        status: visual,
        durationMs: step.duration_ms,
        step,
      };
    } else if (
      execution.status === "awaiting_approval" &&
      execution.current_node_key === node.data.key
    ) {
      states[node.id] = { status: "awaiting_approval", durationMs: null, step: null };
    } else if (execution.status === "running" && execution.current_node_key === node.data.key) {
      states[node.id] = { status: "running", durationMs: null, step: null };
    }
  }

  return states;
}

export interface PollExecutionOptions {
  executionId: string;
  fetchExecution: (id: string) => Promise<WorkflowExecution>;
  onUpdate: (execution: WorkflowExecution) => void;
  onError?: (error: unknown) => void;
  signal: AbortSignal;
  intervalMs?: number;
  maxBackoffMs?: number;
  maxAttempts?: number;
}

/**
 * Polls a workflow execution with exponential backoff on transient errors,
 * abort cleanup on unmount, and immediate stop upon terminal status.
 */
export async function pollExecutionStatus({
  executionId,
  fetchExecution,
  onUpdate,
  onError,
  signal,
  intervalMs = 1500,
  maxBackoffMs = 10000,
  maxAttempts = 120,
}: PollExecutionOptions): Promise<WorkflowExecution | null> {
  let delay = intervalMs;
  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    if (signal.aborted) return null;
    try {
      const exec = await fetchExecution(executionId);
      if (signal.aborted) return null;
      onUpdate(exec);
      if (isTerminalExecutionStatus(exec.status)) {
        return exec;
      }
      delay = intervalMs;
    } catch (error) {
      if (signal.aborted) return null;
      onError?.(error);
      delay = Math.min(delay * 2, maxBackoffMs);
    }

    await new Promise<void>((resolve) => {
      const timer = setTimeout(resolve, delay);
      signal.addEventListener(
        "abort",
        () => {
          clearTimeout(timer);
          resolve();
        },
        { once: true }
      );
    });
  }
  return null;
}
