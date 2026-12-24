"use client";

import { useEffect, useState } from "react";
import { Brain, Loader2, Pencil, Plus, Trash2, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ApiClientError, memoryApi } from "@/lib/api-client";
import type { AgentMemory, MemoryType } from "@/types/knowledge";

const MEMORY_TYPES: { value: MemoryType; label: string }[] = [
  { value: "preference", label: "Preference" },
  { value: "project_context", label: "Project context" },
  { value: "instruction", label: "Instruction" },
  { value: "fact", label: "Fact" },
  { value: "other", label: "Other" },
];

interface AgentMemoryPanelProps {
  agentId: string;
}

export function AgentMemoryPanel({ agentId }: AgentMemoryPanelProps) {
  const [memories, setMemories] = useState<AgentMemory[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [newType, setNewType] = useState<MemoryType>("fact");
  const [newContent, setNewContent] = useState("");
  const [creating, setCreating] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editType, setEditType] = useState<MemoryType>("fact");
  const [editContent, setEditContent] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    memoryApi
      .list(agentId, { limit: 100, offset: 0 })
      .then((response) => {
        if (!active) return;
        setMemories(response.items);
        setErrorMessage(null);
      })
      .catch((error) => {
        if (!active) return;
        setErrorMessage(
          error instanceof ApiClientError ? error.message : "Failed to load agent memories."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [agentId]);

  const activeCount = memories.filter((m) => m.is_active).length;

  async function handleCreate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = newContent.trim();
    if (!trimmed) {
      setErrorMessage("Memory content cannot be empty.");
      return;
    }

    setCreating(true);
    setErrorMessage(null);
    try {
      const created = await memoryApi.create(agentId, {
        memory_type: newType,
        content: trimmed,
        is_active: true,
      });
      setMemories((prev) => [created, ...prev]);
      setNewContent("");
    } catch (error) {
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to add memory."
      );
    } finally {
      setCreating(false);
    }
  }

  function startEdit(memory: AgentMemory) {
    setEditingId(memory.id);
    setEditType(memory.memory_type);
    setEditContent(memory.content);
    setErrorMessage(null);
  }

  async function handleSaveEdit(memoryId: string) {
    const trimmed = editContent.trim();
    if (!trimmed) {
      setErrorMessage("Memory content cannot be empty.");
      return;
    }
    setSavingEdit(true);
    setErrorMessage(null);
    try {
      const updated = await memoryApi.update(agentId, memoryId, {
        memory_type: editType,
        content: trimmed,
      });
      setMemories((prev) => prev.map((m) => (m.id === memoryId ? updated : m)));
      setEditingId(null);
    } catch (error) {
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to update memory."
      );
    } finally {
      setSavingEdit(false);
    }
  }

  async function handleToggleActive(memory: AgentMemory) {
    setBusyId(memory.id);
    setErrorMessage(null);
    try {
      const updated = await memoryApi.update(agentId, memory.id, {
        is_active: !memory.is_active,
      });
      setMemories((prev) => prev.map((m) => (m.id === memory.id ? updated : m)));
    } catch (error) {
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to toggle memory status."
      );
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(memory: AgentMemory) {
    if (!window.confirm("Delete this persistent memory?")) return;
    setBusyId(memory.id);
    setErrorMessage(null);
    try {
      await memoryApi.delete(agentId, memory.id);
      setMemories((prev) => prev.filter((m) => m.id !== memory.id));
    } catch (error) {
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to delete memory."
      );
    } finally {
      setBusyId(null);
    }
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0 pb-4">
        <div className="space-y-1">
          <CardTitle className="flex items-center gap-2">
            <Brain className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            Persistent Memory
          </CardTitle>
          <CardDescription>
            Explicitly curated facts, preferences, and context scoped solely to this agent.
            Conversations are never saved automatically—avoid storing secrets or credentials.
          </CardDescription>
        </div>
        <Badge variant="outline" className="shrink-0 font-mono text-[10px]">
          {activeCount} active
        </Badge>
      </CardHeader>

      <CardContent className="space-y-4">
        <form onSubmit={handleCreate} className="space-y-3 rounded-md border border-border bg-muted/20 p-3.5">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="w-full space-y-1.5 sm:w-44">
              <Label htmlFor="memory-type">Type</Label>
              <select
                id="memory-type"
                value={newType}
                onChange={(event) => setNewType(event.target.value as MemoryType)}
                disabled={creating}
                className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-xs text-foreground shadow-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
              >
                {MEMORY_TYPES.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex-1 space-y-1.5">
              <Label htmlFor="memory-content">Memory</Label>
              <Textarea
                id="memory-content"
                placeholder="e.g. Prefer concise TypeScript examples without unnecessary abstractions."
                value={newContent}
                onChange={(event) => setNewContent(event.target.value)}
                disabled={creating}
                rows={2}
                maxLength={2000}
              />
            </div>
          </div>
          <div className="flex justify-end">
            <Button type="submit" size="sm" disabled={creating || !newContent.trim()}>
              {creating ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                  Adding…
                </>
              ) : (
                <>
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  Add memory
                </>
              )}
            </Button>
          </div>
        </form>

        {errorMessage ? (
          <div
            role="alert"
            className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2 text-xs text-red-700 dark:text-red-300"
          >
            {errorMessage}
          </div>
        ) : null}

        {loading ? (
          <div className="space-y-2" aria-busy="true">
            <div className="h-14 w-full animate-pulse rounded-md bg-muted" />
          </div>
        ) : memories.length === 0 ? (
          <div className="rounded-md border border-dashed border-border bg-muted/20 px-6 py-8 text-center">
            <p className="text-sm font-medium text-foreground">No memories stored</p>
            <p className="mt-1 text-xs text-muted-foreground">
              Add explicit preferences or project context above to persist them across runs.
            </p>
          </div>
        ) : (
          <ul className="divide-y divide-border rounded-md border border-border">
            {memories.map((memory) => {
              const isEditing = editingId === memory.id;
              const isBusy = busyId === memory.id;
              return (
                <li key={memory.id} className="space-y-2 p-3.5">
                  {isEditing ? (
                    <div className="space-y-2.5">
                      <div className="flex flex-col gap-2 sm:flex-row">
                        <select
                          value={editType}
                          onChange={(event) => setEditType(event.target.value as MemoryType)}
                          disabled={savingEdit}
                          className="h-8 rounded-md border border-input bg-background px-2.5 text-xs text-foreground"
                        >
                          {MEMORY_TYPES.map((t) => (
                            <option key={t.value} value={t.value}>
                              {t.label}
                            </option>
                          ))}
                        </select>
                        <Textarea
                          value={editContent}
                          onChange={(event) => setEditContent(event.target.value)}
                          disabled={savingEdit}
                          rows={2}
                          className="flex-1 text-xs"
                        />
                      </div>
                      <div className="flex justify-end gap-2">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-7 px-2.5 text-xs"
                          onClick={() => setEditingId(null)}
                          disabled={savingEdit}
                        >
                          <X className="h-3 w-3" aria-hidden="true" />
                          Cancel
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          className="h-7 px-2.5 text-xs"
                          onClick={() => void handleSaveEdit(memory.id)}
                          disabled={savingEdit}
                        >
                          {savingEdit ? "Saving…" : "Save"}
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <div className="flex items-start justify-between gap-3">
                      <div className="space-y-1.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge variant="neutral" className="text-[10px]">
                            {memory.memory_type.replace("_", " ")}
                          </Badge>
                          <Badge
                            variant={memory.is_active ? "accent" : "outline"}
                            className="text-[10px]"
                          >
                            {memory.is_active ? "Active" : "Inactive"}
                          </Badge>
                          {memory.embedding_model ? (
                            <span className="font-mono text-[10px] text-muted-foreground">
                              embedded: {memory.embedding_model}
                            </span>
                          ) : null}
                        </div>
                        <p className="whitespace-pre-wrap text-xs leading-relaxed text-foreground">
                          {memory.content}
                        </p>
                      </div>
                      <div className="flex shrink-0 items-center gap-1">
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="h-7 px-2 text-[11px]"
                          disabled={isBusy}
                          onClick={() => void handleToggleActive(memory)}
                        >
                          {memory.is_active ? "Deactivate" : "Activate"}
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="h-7 w-7 p-0 text-muted-foreground"
                          disabled={isBusy}
                          onClick={() => startEdit(memory)}
                          aria-label="Edit memory"
                        >
                          <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="h-7 w-7 p-0 text-muted-foreground hover:text-red-600 dark:hover:text-red-400"
                          disabled={isBusy}
                          onClick={() => void handleDelete(memory)}
                          aria-label="Delete memory"
                        >
                          {isBusy ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                          ) : (
                            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                          )}
                        </Button>
                      </div>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
