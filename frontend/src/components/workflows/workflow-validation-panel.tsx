"use client";

import { useState } from "react";
import { AlertCircle, AlertTriangle, CheckCircle2, ChevronDown, ChevronUp } from "lucide-react";

import type { ValidationIssue } from "@/lib/workflows/types";

interface WorkflowValidationPanelProps {
  issues: ValidationIssue[];
  serverError: string | null;
  executionSummary?: string | null;
  onFocusNode?: (nodeId: string) => void;
}

export function WorkflowValidationPanel({
  issues,
  serverError,
  executionSummary,
  onFocusNode,
}: WorkflowValidationPanelProps) {
  const [expanded, setExpanded] = useState(false);
  const errorCount = issues.filter((i) => i.severity === "error").length;
  const warningCount = issues.filter((i) => i.severity === "warning").length;
  const hasAttention = errorCount > 0 || Boolean(serverError);
  const isOpen = expanded || hasAttention;

  return (
    <div className="border-t border-border bg-card">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-4 py-2 text-left text-xs hover:bg-muted/40"
        aria-expanded={isOpen}
      >
        <div className="flex flex-wrap items-center gap-3">
          {hasAttention ? (
            <span className="inline-flex items-center gap-1.5 font-medium text-red-600 dark:text-red-400">
              <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
              {errorCount + (serverError ? 1 : 0)}{" "}
              {errorCount + (serverError ? 1 : 0) === 1 ? "issue" : "issues"}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 font-medium text-emerald-600 dark:text-emerald-400">
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              Graph valid (pre-check)
            </span>
          )}
          {warningCount > 0 ? (
            <span className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-400">
              <AlertTriangle className="h-3 w-3" aria-hidden="true" />
              {warningCount} {warningCount === 1 ? "warning" : "warnings"}
            </span>
          ) : null}
          {executionSummary ? (
            <span className="font-mono text-[11px] text-muted-foreground">{executionSummary}</span>
          ) : null}
        </div>
        <div className="flex items-center gap-2 text-[10px] text-muted-foreground">
          <span className="hidden sm:inline">Backend remains authoritative</span>
          {isOpen ? (
            <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
          )}
        </div>
      </button>

      {isOpen && (serverError || issues.length > 0) ? (
        <div className="max-h-40 space-y-1.5 overflow-y-auto border-t border-border bg-muted/20 px-4 py-2.5 text-xs">
          {serverError ? (
            <div className="flex items-start gap-2 rounded border border-red-500/30 bg-red-500/10 px-2.5 py-1.5 text-red-700 dark:text-red-300">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>
                <strong>Server validation:</strong> {serverError}
              </span>
            </div>
          ) : null}
          {issues.map((issue) => (
            <button
              key={issue.id}
              type="button"
              onClick={() => {
                if (issue.nodeId && onFocusNode) onFocusNode(issue.nodeId);
              }}
              className={`flex w-full items-start gap-2 rounded border px-2.5 py-1.5 text-left transition-colors ${
                issue.severity === "error"
                  ? "border-red-500/25 bg-red-500/5 text-red-700 hover:bg-red-500/10 dark:text-red-300"
                  : "border-amber-500/25 bg-amber-500/5 text-amber-800 hover:bg-amber-500/10 dark:text-amber-300"
              } ${issue.nodeId ? "cursor-pointer" : "cursor-default"}`}
            >
              {issue.severity === "error" ? (
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              ) : (
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              )}
              <span className="flex-1">{issue.message}</span>
              {issue.nodeId ? (
                <span className="shrink-0 font-mono text-[10px] underline">Focus</span>
              ) : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
