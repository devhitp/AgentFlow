"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { BookOpen } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiClientError, knowledgeApi } from "@/lib/api-client";
import type { AgentKnowledgeBinding } from "@/types/knowledge";

interface AgentKnowledgePanelProps {
  agentId: string;
}

export function AgentKnowledgePanel({ agentId }: AgentKnowledgePanelProps) {
  const [bindings, setBindings] = useState<AgentKnowledgeBinding[]>([]);
  const [enabledMap, setEnabledMap] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState(false);

  useEffect(() => {
    let active = true;
    knowledgeApi
      .getAgentKnowledge(agentId)
      .then((response) => {
        if (!active) return;
        setBindings(response.items);
        const initial: Record<string, boolean> = {};
        for (const item of response.items) {
          initial[item.knowledge_base_id] = item.enabled;
        }
        setEnabledMap(initial);
        setErrorMessage(null);
      })
      .catch((error) => {
        if (!active) return;
        setErrorMessage(
          error instanceof ApiClientError
            ? error.message
            : "Failed to load knowledge bindings."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [agentId]);

  const hasChanges = bindings.some(
    (item) => Boolean(enabledMap[item.knowledge_base_id]) !== item.enabled
  );
  const enabledCount = bindings.filter((item) => Boolean(enabledMap[item.knowledge_base_id])).length;

  async function handleSave() {
    setSaving(true);
    setErrorMessage(null);
    setSavedNotice(false);
    try {
      const payload = bindings.map((item) => ({
        knowledge_base_id: item.knowledge_base_id,
        enabled: Boolean(enabledMap[item.knowledge_base_id]),
      }));
      const response = await knowledgeApi.updateAgentKnowledge(agentId, payload);
      setBindings(response.items);
      const updated: Record<string, boolean> = {};
      for (const item of response.items) {
        updated[item.knowledge_base_id] = item.enabled;
      }
      setEnabledMap(updated);
      setSavedNotice(true);
    } catch (error) {
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to save knowledge bindings."
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0 pb-4">
        <div className="space-y-1">
          <CardTitle className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            Knowledge Bases
          </CardTitle>
          <CardDescription>
            Only enabled knowledge bases are queried during execution. Retrieved chunks are passed
            as untrusted reference data with source citations.
          </CardDescription>
        </div>
        <Badge variant="outline" className="shrink-0 font-mono text-[10px]">
          {enabledCount} enabled
        </Badge>
      </CardHeader>

      <CardContent className="space-y-4">
        {loading ? (
          <div className="space-y-2" aria-busy="true">
            <div className="h-14 w-full animate-pulse rounded-md bg-muted" />
          </div>
        ) : bindings.length === 0 ? (
          <div className="rounded-md border border-dashed border-border bg-muted/20 px-6 py-8 text-center">
            <p className="text-sm font-medium text-foreground">No knowledge bases created</p>
            <p className="mt-1 text-xs text-muted-foreground">
              Create a knowledge base and upload documents before attaching it to this agent.
            </p>
            <Button asChild variant="outline" size="sm" className="mt-3">
              <Link href="/knowledge">Open Knowledge Bases</Link>
            </Button>
          </div>
        ) : (
          <div className="space-y-3">
            <ul className="divide-y divide-border rounded-md border border-border">
              {bindings.map((kb) => {
                const isChecked = Boolean(enabledMap[kb.knowledge_base_id]);
                return (
                  <li key={kb.knowledge_base_id} className="p-4">
                    <div className="flex items-start justify-between gap-3">
                      <label className="flex cursor-pointer items-start gap-3">
                        <input
                          type="checkbox"
                          checked={isChecked}
                          disabled={saving}
                          onChange={(event) => {
                            setSavedNotice(false);
                            setEnabledMap((prev) => ({
                              ...prev,
                              [kb.knowledge_base_id]: event.target.checked,
                            }));
                          }}
                          className="mt-0.5 h-4 w-4 rounded border-border accent-zinc-900 dark:accent-zinc-100"
                        />
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <Link
                              href={`/knowledge/${kb.knowledge_base_id}`}
                              className="text-xs font-semibold text-foreground hover:underline"
                            >
                              {kb.name}
                            </Link>
                            <Badge variant="neutral" className="font-mono text-[10px]">
                              {kb.document_count} {kb.document_count === 1 ? "doc" : "docs"}
                            </Badge>
                          </div>
                          {kb.description ? (
                            <p className="text-xs leading-relaxed text-muted-foreground">
                              {kb.description}
                            </p>
                          ) : null}
                        </div>
                      </label>
                      <Badge variant={isChecked ? "accent" : "outline"} className="shrink-0 text-[10px]">
                        {isChecked ? "Enabled" : "Disabled"}
                      </Badge>
                    </div>
                  </li>
                );
              })}
            </ul>

            {errorMessage ? (
              <div
                role="alert"
                className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2 text-xs text-red-700 dark:text-red-300"
              >
                {errorMessage}
              </div>
            ) : null}

            {savedNotice ? (
              <div
                role="status"
                className="rounded-md border border-accent-brand/25 bg-accent-brand/10 px-3.5 py-2 text-xs text-accent-brand"
              >
                Knowledge bindings saved.
              </div>
            ) : null}

            <div className="flex items-center justify-end">
              <Button
                type="button"
                size="sm"
                disabled={saving || !hasChanges}
                onClick={() => void handleSave()}
              >
                {saving ? "Saving…" : "Save knowledge bindings"}
              </Button>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
