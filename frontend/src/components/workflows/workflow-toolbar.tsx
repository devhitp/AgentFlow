"use client";

import Link from "next/link";
import {
  ArrowLeft,
  CheckCircle2,
  History,
  Loader2,
  Play,
  Redo2,
  Save,
  ShieldCheck,
  Undo2,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export type SaveState = "saved" | "dirty" | "saving" | "error";

interface WorkflowToolbarProps {
  workflowId?: string;
  workflowName: string;
  onNameChange: (name: string) => void;
  saveState: SaveState;
  canUndo: boolean;
  canRedo: boolean;
  onUndo: () => void;
  onRedo: () => void;
  onValidate: () => void;
  onSave: () => void;
  onExecute: () => void;
  errorCount: number;
  running: boolean;
  readOnly?: boolean;
}

export function WorkflowToolbar({
  workflowId,
  workflowName,
  onNameChange,
  saveState,
  canUndo,
  canRedo,
  onUndo,
  onRedo,
  onValidate,
  onSave,
  onExecute,
  errorCount,
  running,
  readOnly,
}: WorkflowToolbarProps) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-2.5 border-b border-border bg-card px-3 py-2.5 sm:px-4">
      <div className="flex min-w-0 flex-1 items-center gap-2">
        <Button asChild variant="ghost" size="sm" className="h-8 shrink-0 px-2 text-muted-foreground">
          <Link href={workflowId ? `/workflows/${workflowId}` : "/workflows"} aria-label="Back">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        </Button>

        <Input
          value={workflowName}
          onChange={(event) => onNameChange(event.target.value)}
          placeholder="Untitled Workflow"
          disabled={readOnly}
          className="h-8 max-w-xs text-sm font-medium"
          aria-label="Workflow name"
          maxLength={120}
        />

        {saveState === "saving" ? (
          <Badge variant="outline" className="hidden shrink-0 text-[10px] sm:inline-flex">
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
            Saving…
          </Badge>
        ) : saveState === "dirty" ? (
          <Badge
            variant="outline"
            className="hidden shrink-0 border-amber-500/40 bg-amber-500/10 text-[10px] text-amber-700 dark:text-amber-300 sm:inline-flex"
          >
            Unsaved changes
          </Badge>
        ) : saveState === "error" ? (
          <Badge
            variant="outline"
            className="hidden shrink-0 border-red-500/40 bg-red-500/10 text-[10px] text-red-700 dark:text-red-300 sm:inline-flex"
          >
            Save failed
          </Badge>
        ) : (
          <Badge variant="accent" className="hidden shrink-0 text-[10px] sm:inline-flex">
            <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
            Saved
          </Badge>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        <div className="mr-1 flex items-center gap-1 border-r border-border pr-2">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-8 w-8"
            onClick={onUndo}
            disabled={!canUndo || readOnly}
            title="Undo (Ctrl+Z)"
            aria-label="Undo"
          >
            <Undo2 className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-8 w-8"
            onClick={onRedo}
            disabled={!canRedo || readOnly}
            title="Redo (Ctrl+Shift+Z)"
            aria-label="Redo"
          >
            <Redo2 className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-8 text-xs"
          onClick={onValidate}
          title="Validate workflow DAG"
        >
          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
          Validate
          {errorCount > 0 ? (
            <span className="ml-1 rounded-full bg-red-500/15 px-1.5 text-[10px] text-red-600 dark:text-red-400">
              {errorCount}
            </span>
          ) : null}
        </Button>

        {workflowId ? (
          <Button asChild variant="outline" size="sm" className="h-8 text-xs">
            <Link href={`/workflows/${workflowId}#history`}>
              <History className="h-3.5 w-3.5" aria-hidden="true" />
              History
            </Link>
          </Button>
        ) : null}

        {!readOnly ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-8 text-xs"
            onClick={onSave}
            disabled={saveState === "saving"}
          >
            {saveState === "saving" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Save className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            Save
          </Button>
        ) : null}

        <Button
          type="button"
          size="sm"
          className="h-8 text-xs"
          onClick={onExecute}
          disabled={running || saveState === "saving"}
        >
          {running ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              Running…
            </>
          ) : (
            <>
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              Execute
            </>
          )}
        </Button>
      </div>
    </header>
  );
}
