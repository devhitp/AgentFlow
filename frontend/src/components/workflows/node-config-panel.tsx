"use client";

import { Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  CONDITION_OPERATORS,
  type EditorEdge,
  type EditorEdgeData,
  type EditorNode,
  type EditorNodeData,
} from "@/lib/workflows/types";
import type { Agent } from "@/types/agent";
import type { ConditionOperator } from "@/types/workflow";

interface NodeConfigPanelProps {
  selectedNode: EditorNode | null;
  selectedEdge: EditorEdge | null;
  ownedAgents: Agent[];
  allNodes: EditorNode[];
  onUpdateNode: (nodeId: string, patch: Partial<EditorNodeData>) => void;
  onUpdateEdge: (edgeId: string, patch: Partial<EditorEdgeData>) => void;
  onDeleteNode: (nodeId: string) => void;
  onDeleteEdge: (edgeId: string) => void;
  readOnly?: boolean;
}

export function NodeConfigPanel({
  selectedNode,
  selectedEdge,
  ownedAgents,
  allNodes,
  onUpdateNode,
  onUpdateEdge,
  onDeleteNode,
  onDeleteEdge,
  readOnly,
}: NodeConfigPanelProps) {
  if (!selectedNode && !selectedEdge) {
    return (
      <div className="flex h-full flex-col items-center justify-center px-4 text-center text-xs text-muted-foreground">
        <p className="font-medium text-foreground">Inspector</p>
        <p className="mt-1 leading-relaxed">
          Select a node or edge on the canvas to configure its settings, agent binding, prompt
          template, or routing condition.
        </p>
      </div>
    );
  }

  if (selectedEdge) {
    const data = selectedEdge.data ?? { priority: 0 };
    const isDefault = Boolean(data.isDefault);
    const hasCondition = Boolean(data.hasCondition);
    const agentKeys = allNodes
      .filter((n) => n.data.nodeType === "agent" || n.data.nodeType === "supervisor")
      .map((n) => n.data.key);

    return (
      <div className="space-y-4 text-xs">
        <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
          <div>
            <p className="text-sm font-semibold text-foreground">Edge Routing</p>
            <p className="mt-0.5 font-mono text-[10px] text-muted-foreground">
              {selectedEdge.source} → {selectedEdge.target}
            </p>
          </div>
          {!readOnly ? (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="h-7 w-7 text-muted-foreground hover:text-red-600"
              onClick={() => onDeleteEdge(selectedEdge.id)}
              aria-label="Delete edge"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          ) : null}
        </div>

        <label className="flex items-center gap-2 text-xs text-foreground">
          <input
            type="checkbox"
            checked={isDefault}
            disabled={readOnly}
            onChange={(event) =>
              onUpdateEdge(selectedEdge.id, {
                isDefault: event.target.checked,
                hasCondition: event.target.checked ? false : hasCondition,
              })
            }
            className="h-3.5 w-3.5 rounded border-border"
          />
          Default fallback route
        </label>

        {!isDefault ? (
          <>
            <label className="flex items-center gap-2 text-xs text-foreground">
              <input
                type="checkbox"
                checked={hasCondition}
                disabled={readOnly}
                onChange={(event) =>
                  onUpdateEdge(selectedEdge.id, {
                    hasCondition: event.target.checked,
                    field: data.field ?? "last_output",
                    operator: data.operator ?? "contains",
                    value: data.value ?? "",
                  })
                }
                className="h-3.5 w-3.5 rounded border-border"
              />
              Apply condition rule
            </label>

            {hasCondition ? (
              <div className="space-y-3 rounded-md border border-border bg-muted/20 p-3">
                <div className="space-y-1">
                  <Label htmlFor="edge-field" className="text-[11px]">
                    State field
                  </Label>
                  <select
                    id="edge-field"
                    value={data.field ?? "last_output"}
                    disabled={readOnly}
                    onChange={(event) =>
                      onUpdateEdge(selectedEdge.id, { field: event.target.value })
                    }
                    className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs text-foreground"
                  >
                    <option value="last_output">last_output</option>
                    <option value="input.message">input.message</option>
                    {agentKeys.map((key) => (
                      <option key={key} value={`steps.${key}.output`}>
                        {`steps.${key}.output`}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1">
                  <Label htmlFor="edge-operator" className="text-[11px]">
                    Operator
                  </Label>
                  <select
                    id="edge-operator"
                    value={data.operator ?? "contains"}
                    disabled={readOnly}
                    onChange={(event) =>
                      onUpdateEdge(selectedEdge.id, {
                        operator: event.target.value as ConditionOperator,
                      })
                    }
                    className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs text-foreground"
                  >
                    {CONDITION_OPERATORS.map((op) => (
                      <option key={op} value={op}>
                        {op}
                      </option>
                    ))}
                  </select>
                </div>

                {data.operator !== "not_empty" ? (
                  <div className="space-y-1">
                    <Label htmlFor="edge-value" className="text-[11px]">
                      Comparison value
                    </Label>
                    <Input
                      id="edge-value"
                      value={data.value ?? ""}
                      disabled={readOnly}
                      onChange={(event) =>
                        onUpdateEdge(selectedEdge.id, { value: event.target.value })
                      }
                      placeholder="e.g. approved"
                      className="h-8 text-xs"
                    />
                  </div>
                ) : null}

                <div className="space-y-1">
                  <Label htmlFor="edge-priority" className="text-[11px]">
                    Priority (lower evaluates first)
                  </Label>
                  <Input
                    id="edge-priority"
                    type="number"
                    min={0}
                    max={1000}
                    value={data.priority ?? 0}
                    disabled={readOnly}
                    onChange={(event) =>
                      onUpdateEdge(selectedEdge.id, {
                        priority: Math.max(0, Number.parseInt(event.target.value, 10) || 0),
                      })
                    }
                    className="h-8 font-mono text-xs"
                  />
                </div>
              </div>
            ) : null}
          </>
        ) : (
          <p className="text-[11px] text-muted-foreground">
            Taken only when no conditional sibling branch matches.
          </p>
        )}
      </div>
    );
  }

  const node = selectedNode!;
  const data = node.data;
  const activeAgents = ownedAgents.filter((a) => a.is_active);
  const selectedAgent = data.agentId ? ownedAgents.find((a) => a.id === data.agentId) : undefined;
  const canDelete = !readOnly && data.nodeType !== "start";

  return (
    <div className="space-y-4 text-xs">
      <div className="flex items-start justify-between gap-2 border-b border-border pb-3">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <p className="truncate text-sm font-semibold text-foreground">{data.label}</p>
            <Badge variant="outline" className="text-[10px]">
              {data.nodeType}
            </Badge>
          </div>
          <p className="mt-0.5 font-mono text-[10px] text-muted-foreground">{data.key}</p>
        </div>
        {canDelete ? (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-7 w-7 text-muted-foreground hover:text-red-600"
            onClick={() => onDeleteNode(node.id)}
            aria-label={`Delete ${data.key}`}
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
        ) : null}
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="node-label" className="text-[11px]">
          Display label
        </Label>
        <Input
          id="node-label"
          value={data.label}
          disabled={readOnly}
          onChange={(event) => onUpdateNode(node.id, { label: event.target.value })}
          className="h-8 text-xs"
        />
      </div>

      {data.nodeType === "start" || data.nodeType === "end" ? (
        <div className="space-y-1.5">
          <Label htmlFor="node-desc" className="text-[11px]">
            {data.nodeType === "start" ? "Input description" : "Output description"}
          </Label>
          <Textarea
            id="node-desc"
            rows={2}
            value={data.description ?? ""}
            disabled={readOnly}
            onChange={(event) => onUpdateNode(node.id, { description: event.target.value })}
            className="text-xs"
          />
          <p className="text-[10px] text-muted-foreground">
            Label and description on {data.nodeType} nodes are editor-only (backend schema forbids
            config fields on {data.nodeType} nodes).
          </p>
        </div>
      ) : null}

      {data.nodeType === "agent" ? (
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="node-agent" className="text-[11px]">
              Agent (active owned agents)
            </Label>
            <select
              id="node-agent"
              value={data.agentId ?? ""}
              disabled={readOnly}
              onChange={(event) => {
                const picked = ownedAgents.find((a) => a.id === event.target.value);
                onUpdateNode(node.id, {
                  agentId: picked?.id ?? null,
                  agentName: picked?.name ?? null,
                  agentProvider: picked?.provider ?? null,
                  agentModel: picked?.model_name ?? null,
                  agentIsActive: picked?.is_active ?? null,
                  label: picked ? picked.name : data.label,
                });
              }}
              className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs text-foreground"
            >
              <option value="">Select an agent…</option>
              {activeAgents.map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {agent.name} ({agent.model_name})
                </option>
              ))}
              {selectedAgent && !selectedAgent.is_active ? (
                <option value={selectedAgent.id} disabled>
                  {selectedAgent.name} (inactive)
                </option>
              ) : null}
            </select>
          </div>

          {selectedAgent ? (
            <div className="rounded-md border border-border bg-muted/20 p-2.5 text-[11px]">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-foreground">{selectedAgent.name}</span>
                <Badge variant={selectedAgent.is_active ? "accent" : "outline"} className="text-[9px]">
                  {selectedAgent.is_active ? "Active" : "Inactive"}
                </Badge>
              </div>
              <p className="mt-1 font-mono text-[10px] text-muted-foreground">
                {selectedAgent.provider}:{selectedAgent.model_name}
              </p>
              <p className="mt-1 text-[10px] text-muted-foreground">
                Inherits this agent&apos;s authorized tools, knowledge bases, and persistent memory.
              </p>
            </div>
          ) : null}

          <div className="space-y-1.5">
            <Label htmlFor="node-template" className="text-[11px]">
              Prompt template
            </Label>
            <Textarea
              id="node-template"
              rows={4}
              value={data.promptTemplate ?? ""}
              disabled={readOnly}
              onChange={(event) => onUpdateNode(node.id, { promptTemplate: event.target.value })}
              placeholder="{{input.message}}"
              className="font-mono text-[11px]"
            />
            <p className="text-[10px] leading-snug text-muted-foreground">
              Allowed variables:{" "}
              <code className="font-mono text-foreground">{"{{input.message}}"}</code> and{" "}
              <code className="font-mono text-foreground">{"{{steps.<node_key>.output}}"}</code>.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1">
              <Label htmlFor="agent-timeout" className="text-[11px]">
                Timeout (s)
              </Label>
              <Input
                id="agent-timeout"
                type="number"
                min={1}
                max={300}
                value={data.timeoutSeconds ?? ""}
                disabled={readOnly}
                placeholder="default"
                onChange={(event) =>
                  onUpdateNode(node.id, {
                    timeoutSeconds: event.target.value
                      ? Number.parseInt(event.target.value, 10)
                      : null,
                  })
                }
                className="h-8 font-mono text-xs"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="agent-retries" className="text-[11px]">
                Max retries
              </Label>
              <Input
                id="agent-retries"
                type="number"
                min={0}
                max={3}
                value={data.maxRetries ?? 0}
                disabled={readOnly}
                onChange={(event) =>
                  onUpdateNode(node.id, {
                    maxRetries: Math.min(3, Math.max(0, Number.parseInt(event.target.value, 10) || 0)),
                  })
                }
                className="h-8 font-mono text-xs"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="agent-allowed-tools" className="text-[11px]">
              Allowed tools override (optional, comma-separated)
            </Label>
            <Input
              id="agent-allowed-tools"
              value={(data.allowedTools ?? []).join(", ")}
              disabled={readOnly}
              placeholder="Restrict to subset e.g. calculator, current_datetime"
              onChange={(event) =>
                onUpdateNode(node.id, {
                  allowedTools: event.target.value
                    .split(",")
                    .map((s) => s.trim())
                    .filter(Boolean),
                })
              }
              className="h-8 font-mono text-[11px]"
            />
            <p className="text-[10px] text-muted-foreground">
              Only narrows this agent&apos;s existing tool bindings; never grants new tools.
            </p>
          </div>
        </div>
      ) : null}

      {data.nodeType === "supervisor" ? (
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="supervisor-agent" className="text-[11px]">
              Supervisor agent
            </Label>
            <select
              id="supervisor-agent"
              value={data.agentId ?? ""}
              disabled={readOnly}
              onChange={(event) => {
                const picked = ownedAgents.find((a) => a.id === event.target.value);
                onUpdateNode(node.id, {
                  agentId: picked?.id ?? null,
                  agentName: picked?.name ?? null,
                  agentProvider: picked?.provider ?? null,
                  agentModel: picked?.model_name ?? null,
                  agentIsActive: picked?.is_active ?? null,
                });
              }}
              className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs text-foreground"
            >
              <option value="">Select supervisor agent…</option>
              {activeAgents.map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {agent.name} ({agent.model_name})
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <Label className="text-[11px]">Delegate worker agents</Label>
            <div className="max-h-36 space-y-1 overflow-y-auto rounded-md border border-border bg-muted/20 p-2">
              {activeAgents.length === 0 ? (
                <p className="text-[10px] text-muted-foreground">No active agents available.</p>
              ) : (
                activeAgents.map((agent) => {
                  const selectedList = data.delegateAgentIds ?? [];
                  const checked = selectedList.includes(agent.id);
                  return (
                    <label key={agent.id} className="flex items-center gap-2 text-[11px]">
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={readOnly}
                        onChange={(event) => {
                          const next = event.target.checked
                            ? [...selectedList, agent.id]
                            : selectedList.filter((id) => id !== agent.id);
                          onUpdateNode(node.id, { delegateAgentIds: next });
                        }}
                        className="h-3.5 w-3.5 rounded border-border"
                      />
                      <span className="truncate">{agent.name}</span>
                    </label>
                  );
                })
              )}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1">
              <Label htmlFor="supervisor-strategy" className="text-[11px]">
                Strategy
              </Label>
              <select
                id="supervisor-strategy"
                value={data.delegationStrategy ?? "auto"}
                disabled={readOnly}
                onChange={(event) =>
                  onUpdateNode(node.id, {
                    delegationStrategy: event.target.value as "auto" | "round_robin",
                  })
                }
                className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs text-foreground"
              >
                <option value="auto">Auto (LLM JSON)</option>
                <option value="round_robin">Round robin</option>
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="supervisor-max-delegations" className="text-[11px]">
                Max delegations
              </Label>
              <Input
                id="supervisor-max-delegations"
                type="number"
                min={1}
                max={6}
                value={data.maxDelegations ?? 3}
                disabled={readOnly}
                onChange={(event) =>
                  onUpdateNode(node.id, {
                    maxDelegations: Math.min(
                      6,
                      Math.max(1, Number.parseInt(event.target.value, 10) || 1)
                    ),
                  })
                }
                className="h-8 font-mono text-xs"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="supervisor-instructions" className="text-[11px]">
              Coordination instructions
            </Label>
            <Textarea
              id="supervisor-instructions"
              rows={2}
              value={data.instructions ?? ""}
              disabled={readOnly}
              onChange={(event) => onUpdateNode(node.id, { instructions: event.target.value })}
              className="text-xs"
            />
          </div>
        </div>
      ) : null}

      {data.nodeType === "approval" ? (
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="approval-desc" className="text-[11px]">
              Description
            </Label>
            <Input
              id="approval-desc"
              value={data.description ?? ""}
              disabled={readOnly}
              onChange={(event) => onUpdateNode(node.id, { description: event.target.value })}
              placeholder="Optional summary shown in the approvals inbox"
              className="h-8 text-xs"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="approval-instructions" className="text-[11px]">
              Reviewer instructions
            </Label>
            <Textarea
              id="approval-instructions"
              rows={3}
              value={data.instructions ?? ""}
              disabled={readOnly}
              onChange={(event) => onUpdateNode(node.id, { instructions: event.target.value })}
              placeholder="Review the agent output before approving continuation."
              className="text-xs"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="approval-context" className="text-[11px]">
              Context template (optional)
            </Label>
            <Textarea
              id="approval-context"
              rows={2}
              value={data.contextTemplate ?? ""}
              disabled={readOnly}
              onChange={(event) => onUpdateNode(node.id, { contextTemplate: event.target.value })}
              placeholder="Defaults to previous step output"
              className="font-mono text-[11px]"
            />
            <p className="text-[10px] text-muted-foreground">
              Allowed:{" "}
              <code className="font-mono text-foreground">{"{{input.message}}"}</code> or{" "}
              <code className="font-mono text-foreground">{"{{steps.<key>.output}}"}</code>.
            </p>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="approval-timeout" className="text-[11px]">
              Expiration timeout (seconds, optional)
            </Label>
            <Input
              id="approval-timeout"
              type="number"
              min={10}
              max={604800}
              value={data.timeoutSeconds ?? ""}
              disabled={readOnly}
              onChange={(event) => {
                const raw = event.target.value.trim();
                onUpdateNode(node.id, {
                  timeoutSeconds: raw ? Math.max(10, Number.parseInt(raw, 10) || 10) : null,
                });
              }}
              placeholder="No expiration"
              className="h-8 font-mono text-xs"
            />
          </div>
        </div>
      ) : null}

      {data.nodeType === "condition" ? (
        <div className="space-y-3">
          <p className="text-[11px] leading-relaxed text-muted-foreground">
            Default rule applied to outgoing branches unless overridden directly on an edge.
            Compiles cleanly into backend conditional edges on save.
          </p>

          <div className="space-y-1.5">
            <Label htmlFor="cond-field" className="text-[11px]">
              State field
            </Label>
            <select
              id="cond-field"
              value={data.conditionField ?? "last_output"}
              disabled={readOnly}
              onChange={(event) => onUpdateNode(node.id, { conditionField: event.target.value })}
              className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs text-foreground"
            >
              <option value="last_output">last_output</option>
              <option value="input.message">input.message</option>
              {allNodes
                .filter((n) => n.data.nodeType === "agent")
                .map((n) => (
                  <option key={n.data.key} value={`steps.${n.data.key}.output`}>
                    {`steps.${n.data.key}.output`}
                  </option>
                ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="cond-op" className="text-[11px]">
              Operator
            </Label>
            <select
              id="cond-op"
              value={data.conditionOperator ?? "contains"}
              disabled={readOnly}
              onChange={(event) =>
                onUpdateNode(node.id, {
                  conditionOperator: event.target.value as ConditionOperator,
                })
              }
              className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs text-foreground"
            >
              {CONDITION_OPERATORS.map((op) => (
                <option key={op} value={op}>
                  {op}
                </option>
              ))}
            </select>
          </div>

          {data.conditionOperator !== "not_empty" ? (
            <div className="space-y-1.5">
              <Label htmlFor="cond-val" className="text-[11px]">
                Comparison value
              </Label>
              <Input
                id="cond-val"
                value={data.conditionValue ?? ""}
                disabled={readOnly}
                onChange={(event) => onUpdateNode(node.id, { conditionValue: event.target.value })}
                placeholder="e.g. yes"
                className="h-8 text-xs"
              />
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
