"use client";

import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Wrench } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiClientError, toolsApi } from "@/lib/api-client";
import type { AgentToolBinding } from "@/types/tool";

interface AgentToolsPanelProps {
  agentId: string;
}

export function AgentToolsPanel({ agentId }: AgentToolsPanelProps) {
  const [tools, setTools] = useState<AgentToolBinding[]>([]);
  const [enabledMap, setEnabledMap] = useState<Record<string, boolean>>({});
  const [expandedSchemas, setExpandedSchemas] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState(false);

  useEffect(() => {
    let active = true;
    toolsApi
      .getAgentTools(agentId)
      .then((response) => {
        if (!active) return;
        setTools(response.items);
        const initialMap: Record<string, boolean> = {};
        for (const item of response.items) {
          initialMap[item.name] = item.enabled;
        }
        setEnabledMap(initialMap);
        setErrorMessage(null);
      })
      .catch((error) => {
        if (!active) return;
        setErrorMessage(
          error instanceof ApiClientError ? error.message : "Failed to load tool configuration."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [agentId]);

  const hasChanges = tools.some((tool) => Boolean(enabledMap[tool.name]) !== tool.enabled);
  const enabledCount = tools.filter((tool) => Boolean(enabledMap[tool.name])).length;

  async function handleSave() {
    setSaving(true);
    setErrorMessage(null);
    setSavedNotice(false);
    try {
      const bindings = tools.map((tool) => ({
        tool_name: tool.name,
        enabled: Boolean(enabledMap[tool.name]),
      }));
      const response = await toolsApi.updateAgentTools(agentId, bindings);
      setTools(response.items);
      const updatedMap: Record<string, boolean> = {};
      for (const item of response.items) {
        updatedMap[item.name] = item.enabled;
      }
      setEnabledMap(updatedMap);
      setSavedNotice(true);
    } catch (error) {
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to save tool permissions."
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
            <Wrench className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            Authorized Tools
          </CardTitle>
          <CardDescription>
            Only enabled tools are sent to the model and permitted to execute during runs.
          </CardDescription>
        </div>
        <Badge variant="outline" className="shrink-0 font-mono text-[10px]">
          {enabledCount} enabled
        </Badge>
      </CardHeader>

      <CardContent className="space-y-4">
        {loading ? (
          <div className="space-y-2" aria-busy="true">
            <div className="h-16 w-full animate-pulse rounded-md bg-muted" />
            <div className="h-16 w-full animate-pulse rounded-md bg-muted" />
          </div>
        ) : tools.length === 0 ? (
          <div className="rounded-md border border-dashed border-border bg-muted/20 px-6 py-8 text-center">
            <p className="text-sm font-medium text-foreground">No registered tools available</p>
            <p className="mt-1 text-xs text-muted-foreground">
              Tools must be explicitly registered on the backend before they can be enabled.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            <ul className="divide-y divide-border rounded-md border border-border">
              {tools.map((tool) => {
                const isChecked = Boolean(enabledMap[tool.name]);
                const isExpanded = Boolean(expandedSchemas[tool.name]);
                return (
                  <li key={tool.name} className="space-y-2.5 p-4">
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
                              [tool.name]: event.target.checked,
                            }));
                          }}
                          className="mt-0.5 h-4 w-4 rounded border-border accent-zinc-900 dark:accent-zinc-100"
                        />
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-xs font-semibold text-foreground">
                              {tool.name}
                            </span>
                            <Badge variant="neutral" className="text-[10px]">
                              {tool.permission}
                            </Badge>
                            <span className="font-mono text-[10px] text-muted-foreground">
                              timeout: {tool.timeout_seconds}s
                            </span>
                          </div>
                          <p className="text-xs leading-relaxed text-muted-foreground">
                            {tool.description}
                          </p>
                        </div>
                      </label>
                      <Badge variant={isChecked ? "accent" : "outline"} className="shrink-0 text-[10px]">
                        {isChecked ? "Enabled" : "Disabled"}
                      </Badge>
                    </div>

                    <div className="pl-7">
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedSchemas((prev) => ({
                            ...prev,
                            [tool.name]: !prev[tool.name],
                          }))
                        }
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-muted-foreground hover:text-foreground"
                      >
                        {isExpanded ? (
                          <ChevronDown className="h-3 w-3" aria-hidden="true" />
                        ) : (
                          <ChevronRight className="h-3 w-3" aria-hidden="true" />
                        )}
                        Input schema
                      </button>
                      {isExpanded ? (
                        <pre className="mt-2 overflow-x-auto rounded-md border border-border bg-muted/40 p-3 font-mono text-[11px] leading-relaxed text-foreground">
                          {JSON.stringify(tool.input_schema, null, 2)}
                        </pre>
                      ) : null}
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
                Tool permissions saved.
              </div>
            ) : null}

            <div className="flex items-center justify-end">
              <Button
                type="button"
                size="sm"
                disabled={saving || !hasChanges}
                onClick={() => void handleSave()}
              >
                {saving ? "Saving…" : "Save tool permissions"}
              </Button>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
