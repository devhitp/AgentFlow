"use client";

import { useState } from "react";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { Agent } from "@/types/agent";
import type {
  ConditionOperator,
  Workflow,
  WorkflowCreateInput,
  WorkflowEdge,
  WorkflowNode,
} from "@/types/workflow";

interface EditableAgentNode {
  localId: string;
  key: string;
  agentId: string;
  promptTemplate: string;
}

interface EditableConditionalEdge {
  localId: string;
  source: string;
  target: string;
  isDefault: boolean;
  field: string;
  operator: ConditionOperator;
  value: string;
  priority: number;
}

interface WorkflowFormProps {
  ownedAgents: Agent[];
  initialWorkflow?: Workflow;
  submitLabel: string;
  onSubmit: (payload: WorkflowCreateInput) => Promise<void>;
  onCancel?: () => void;
  serverError?: string | null;
}

const KEY_PATTERN = /^[a-zA-Z0-9_-]+$/;

function buildInitialNodes(workflow: Workflow | undefined, agents: Agent[]): EditableAgentNode[] {
  if (workflow) {
    return workflow.nodes
      .filter((n) => n.type === "agent")
      .map((n, idx) => ({
        localId: `node-${idx}-${n.key}`,
        key: n.key,
        agentId: n.agent_id ?? "",
        promptTemplate: n.config?.prompt_template ?? "",
      }));
  }
  const firstAgentId = agents.find((a) => a.is_active)?.id ?? agents[0]?.id ?? "";
  return [
    {
      localId: "node-1",
      key: "step_1",
      agentId: firstAgentId,
      promptTemplate: "{{input.message}}",
    },
  ];
}

function buildInitialCustomEdges(workflow: Workflow | undefined): EditableConditionalEdge[] {
  if (!workflow) return [];
  return workflow.edges
    .filter((e) => Boolean(e.condition) || e.is_default)
    .map((e, idx) => ({
      localId: `edge-${idx}`,
      source: e.source,
      target: e.target,
      isDefault: Boolean(e.is_default || e.condition?.is_default),
      field: e.condition?.field ?? "last_output",
      operator: e.condition?.operator ?? "contains",
      value: e.condition?.value ?? "",
      priority: e.priority ?? idx,
    }));
}

export function WorkflowForm({
  ownedAgents,
  initialWorkflow,
  submitLabel,
  onSubmit,
  onCancel,
  serverError,
}: WorkflowFormProps) {
  const [name, setName] = useState(initialWorkflow?.name ?? "");
  const [description, setDescription] = useState(initialWorkflow?.description ?? "");
  const [isActive, setIsActive] = useState(initialWorkflow?.is_active ?? true);
  const [agentNodes, setAgentNodes] = useState<EditableAgentNode[]>(() =>
    buildInitialNodes(initialWorkflow, ownedAgents)
  );
  const [useCustomRouting, setUseCustomRouting] = useState(() =>
    Boolean(
      initialWorkflow?.edges.some((e) => Boolean(e.condition) || e.is_default)
    )
  );
  const [customEdges, setCustomEdges] = useState<EditableConditionalEdge[]>(() =>
    buildInitialCustomEdges(initialWorkflow)
  );
  const [clientError, setClientError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const allNodeKeys = ["start", ...agentNodes.map((n) => n.key.trim()).filter(Boolean), "end"];

  function addAgentNode() {
    const nextNum = agentNodes.length + 1;
    const defaultAgent = ownedAgents.find((a) => a.is_active)?.id ?? ownedAgents[0]?.id ?? "";
    const prevKey = agentNodes[agentNodes.length - 1]?.key.trim();
    setAgentNodes((prev) => [
      ...prev,
      {
        localId: `node-${Date.now()}-${nextNum}`,
        key: `step_${nextNum}`,
        agentId: defaultAgent,
        promptTemplate: prevKey ? `{{steps.${prevKey}.output}}` : "{{input.message}}",
      },
    ]);
  }

  function moveNode(index: number, direction: -1 | 1) {
    const target = index + direction;
    if (target < 0 || target >= agentNodes.length) return;
    setAgentNodes((prev) => {
      const copy = [...prev];
      const temp = copy[index];
      copy[index] = copy[target];
      copy[target] = temp;
      return copy;
    });
  }

  function removeNode(index: number) {
    setAgentNodes((prev) => prev.filter((_, i) => i !== index));
  }

  function addCustomEdge() {
    const source = agentNodes[0]?.key.trim() || "start";
    const target = agentNodes[1]?.key.trim() || "end";
    setCustomEdges((prev) => [
      ...prev,
      {
        localId: `edge-${Date.now()}-${prev.length}`,
        source,
        target,
        isDefault: false,
        field: "last_output",
        operator: "contains",
        value: "",
        priority: prev.length,
      },
    ]);
  }

  function buildPayload(): WorkflowCreateInput | null {
    setClientError(null);
    const trimmedName = name.trim();
    if (!trimmedName) {
      setClientError("Workflow name is required.");
      return null;
    }
    if (agentNodes.length === 0) {
      setClientError("Add at least one agent node to the workflow.");
      return null;
    }

    const seenKeys = new Set<string>(["start", "end"]);
    for (const node of agentNodes) {
      const key = node.key.trim();
      if (!key || !KEY_PATTERN.test(key)) {
        setClientError(
          `Node key "${node.key}" must contain only letters, numbers, underscores, or hyphens.`
        );
        return null;
      }
      if (seenKeys.has(key)) {
        setClientError(`Duplicate or reserved node key "${key}".`);
        return null;
      }
      seenKeys.add(key);
      if (!node.agentId) {
        setClientError(`Select an owned agent for node "${key}".`);
        return null;
      }
    }

    const nodes: WorkflowNode[] = [
      { key: "start", type: "start" },
      ...agentNodes.map((n) => ({
        key: n.key.trim(),
        type: "agent" as const,
        agent_id: n.agentId,
        config: n.promptTemplate.trim()
          ? { prompt_template: n.promptTemplate }
          : null,
      })),
      { key: "end", type: "end" },
    ];

    let edges: WorkflowEdge[];
    if (!useCustomRouting || customEdges.length === 0) {
      // Sequential chain: start -> node[0] -> node[1] -> ... -> end
      edges = [];
      const chain = ["start", ...agentNodes.map((n) => n.key.trim()), "end"];
      for (let i = 0; i < chain.length - 1; i += 1) {
        edges.push({
          source: chain[i],
          target: chain[i + 1],
          priority: 0,
          is_default: false,
        });
      }
    } else {
      // Start with custom edges and connect any source lacking outgoing edge sequentially if desired.
      edges = customEdges.map((e) => {
        if (e.isDefault) {
          return {
            source: e.source,
            target: e.target,
            is_default: true,
            priority: e.priority,
            condition: null,
          };
        }
        return {
          source: e.source,
          target: e.target,
          is_default: false,
          priority: e.priority,
          condition: {
            field: e.field.trim(),
            operator: e.operator,
            value: e.operator === "not_empty" ? null : e.value,
            is_default: false,
          },
        };
      });

      // Automatically link start -> first node if user didn't add a start edge explicitly.
      if (!edges.some((e) => e.source === "start")) {
        edges.unshift({
          source: "start",
          target: agentNodes[0].key.trim(),
          priority: 0,
          is_default: false,
        });
      }
      // Link any agent node that has no outgoing edge directly to the next node or end.
      for (let i = 0; i < agentNodes.length; i += 1) {
        const key = agentNodes[i].key.trim();
        if (!edges.some((e) => e.source === key)) {
          edges.push({
            source: key,
            target: agentNodes[i + 1]?.key.trim() ?? "end",
            priority: 0,
            is_default: false,
          });
        }
      }
    }

    return {
      name: trimmedName,
      description: description.trim() || null,
      is_active: isActive,
      nodes,
      edges,
    };
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload = buildPayload();
    if (!payload) return;

    setSubmitting(true);
    try {
      await onSubmit(payload);
    } finally {
      setSubmitting(false);
    }
  }

  const displayError = clientError || serverError;

  return (
    <form onSubmit={handleSubmit} className="space-y-6" noValidate>
      <Card>
        <CardHeader>
          <CardTitle>Workflow Details</CardTitle>
          <CardDescription>
            Workflows execute as validated directed acyclic graphs (DAGs) powered by LangGraph.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="workflow-name">Name</Label>
            <Input
              id="workflow-name"
              placeholder="Research and Analysis"
              value={name}
              onChange={(event) => setName(event.target.value)}
              disabled={submitting}
              maxLength={120}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="workflow-description">Description (optional)</Label>
            <Input
              id="workflow-description"
              placeholder="Collects findings with one agent and summarizes them with another."
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              disabled={submitting}
              maxLength={2000}
            />
          </div>

          <label className="flex cursor-pointer items-center gap-2.5 text-sm text-foreground">
            <input
              type="checkbox"
              checked={isActive}
              onChange={(event) => setIsActive(event.target.checked)}
              disabled={submitting}
              className="h-4 w-4 rounded border-border accent-zinc-900 dark:accent-zinc-100"
            />
            <span>Active workflow</span>
          </label>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
          <div className="space-y-1">
            <CardTitle>Agent Nodes</CardTitle>
            <CardDescription>
              Order agents sequentially and reference{" "}
              <code className="font-mono text-foreground">{"{{input.message}}"}</code> or{" "}
              <code className="font-mono text-foreground">{"{{steps.<node_key>.output}}"}</code>.
            </CardDescription>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={addAgentNode}
            disabled={submitting || ownedAgents.length === 0}
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            Add step
          </Button>
        </CardHeader>
        <CardContent className="space-y-3">
          {ownedAgents.length === 0 ? (
            <div className="rounded-md border border-dashed border-border bg-muted/20 p-6 text-center text-xs text-muted-foreground">
              You do not have any agents yet. Create an agent first before building a workflow.
            </div>
          ) : (
            agentNodes.map((node, index) => (
              <div
                key={node.localId}
                className="space-y-3 rounded-md border border-border bg-muted/15 p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Badge variant="neutral" className="font-mono text-[10px]">
                      Step {index + 1}
                    </Badge>
                    <span className="font-mono text-xs text-muted-foreground">
                      {node.key || "unnamed"}
                    </span>
                  </div>
                  <div className="flex items-center gap-1">
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="h-7 w-7"
                      onClick={() => moveNode(index, -1)}
                      disabled={index === 0 || submitting}
                      aria-label="Move step up"
                    >
                      <ArrowUp className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="h-7 w-7"
                      onClick={() => moveNode(index, 1)}
                      disabled={index === agentNodes.length - 1 || submitting}
                      aria-label="Move step down"
                    >
                      <ArrowDown className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="h-7 w-7 text-red-600 hover:bg-red-500/10 hover:text-red-700 dark:text-red-400"
                      onClick={() => removeNode(index)}
                      disabled={agentNodes.length <= 1 || submitting}
                      aria-label="Remove step"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor={`node-key-${node.localId}`}>Node Key</Label>
                    <Input
                      id={`node-key-${node.localId}`}
                      className="font-mono text-xs"
                      value={node.key}
                      onChange={(event) => {
                        const value = event.target.value;
                        setAgentNodes((prev) =>
                          prev.map((item, i) => (i === index ? { ...item, key: value } : item))
                        );
                      }}
                      disabled={submitting}
                      placeholder="research"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor={`node-agent-${node.localId}`}>Owned Agent</Label>
                    <select
                      id={`node-agent-${node.localId}`}
                      value={node.agentId}
                      onChange={(event) => {
                        const value = event.target.value;
                        setAgentNodes((prev) =>
                          prev.map((item, i) => (i === index ? { ...item, agentId: value } : item))
                        );
                      }}
                      disabled={submitting}
                      className="flex h-9 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <option value="">Select an agent…</option>
                      {ownedAgents.map((agent) => (
                        <option key={agent.id} value={agent.id}>
                          {agent.name} ({agent.model_name})
                          {agent.is_active ? "" : " [Inactive]"}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor={`node-prompt-${node.localId}`}>
                    Prompt Template (optional)
                  </Label>
                  <Textarea
                    id={`node-prompt-${node.localId}`}
                    className="min-h-[76px] font-mono text-xs"
                    placeholder="Leave blank to pass previous step output or {{input.message}}"
                    value={node.promptTemplate}
                    onChange={(event) => {
                      const value = event.target.value;
                      setAgentNodes((prev) =>
                        prev.map((item, i) =>
                          i === index ? { ...item, promptTemplate: value } : item
                        )
                      );
                    }}
                    disabled={submitting}
                  />
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
          <div className="space-y-1">
            <CardTitle>Conditional Routing (Optional)</CardTitle>
            <CardDescription>
              Leave unchecked for sequential execution. Enable to define explicit conditional and
              default branches.
            </CardDescription>
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-foreground">
            <input
              type="checkbox"
              checked={useCustomRouting}
              onChange={(event) => setUseCustomRouting(event.target.checked)}
              disabled={submitting}
              className="h-4 w-4 rounded border-border accent-zinc-900 dark:accent-zinc-100"
            />
            Custom routes
          </label>
        </CardHeader>

        {useCustomRouting ? (
          <CardContent className="space-y-3">
            {customEdges.map((edge, index) => (
              <div
                key={edge.localId}
                className="space-y-3 rounded-md border border-border bg-muted/15 p-3.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-medium text-foreground">
                    <span>Route #{index + 1}</span>
                    {edge.isDefault ? <Badge variant="outline">Default fallback</Badge> : null}
                  </div>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2 text-xs text-red-600 dark:text-red-400"
                    onClick={() => setCustomEdges((prev) => prev.filter((_, i) => i !== index))}
                  >
                    Remove
                  </Button>
                </div>

                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="space-y-1">
                    <Label>From</Label>
                    <select
                      value={edge.source}
                      onChange={(event) =>
                        setCustomEdges((prev) =>
                          prev.map((item, i) =>
                            i === index ? { ...item, source: event.target.value } : item
                          )
                        )
                      }
                      className="flex h-9 w-full rounded-md border border-border bg-background px-2 text-xs"
                    >
                      {allNodeKeys
                        .filter((k) => k !== "end")
                        .map((k) => (
                          <option key={k} value={k}>
                            {k}
                          </option>
                        ))}
                    </select>
                  </div>
                  <div className="space-y-1">
                    <Label>To</Label>
                    <select
                      value={edge.target}
                      onChange={(event) =>
                        setCustomEdges((prev) =>
                          prev.map((item, i) =>
                            i === index ? { ...item, target: event.target.value } : item
                          )
                        )
                      }
                      className="flex h-9 w-full rounded-md border border-border bg-background px-2 text-xs"
                    >
                      {allNodeKeys
                        .filter((k) => k !== "start")
                        .map((k) => (
                          <option key={k} value={k}>
                            {k}
                          </option>
                        ))}
                    </select>
                  </div>
                  <div className="space-y-1">
                    <Label>Priority</Label>
                    <Input
                      type="number"
                      min={0}
                      max={1000}
                      value={edge.priority}
                      onChange={(event) =>
                        setCustomEdges((prev) =>
                          prev.map((item, i) =>
                            i === index ? { ...item, priority: Number(event.target.value) } : item
                          )
                        )
                      }
                      className="h-9 text-xs"
                    />
                  </div>
                </div>

                <label className="flex cursor-pointer items-center gap-2 text-xs text-muted-foreground">
                  <input
                    type="checkbox"
                    checked={edge.isDefault}
                    onChange={(event) =>
                      setCustomEdges((prev) =>
                        prev.map((item, i) =>
                          i === index ? { ...item, isDefault: event.target.checked } : item
                        )
                      )
                    }
                    className="h-3.5 w-3.5 rounded border-border"
                  />
                  Mark as default fallback route
                </label>

                {!edge.isDefault ? (
                  <div className="grid gap-3 sm:grid-cols-3">
                    <div className="space-y-1">
                      <Label>Field</Label>
                      <Input
                        value={edge.field}
                        onChange={(event) =>
                          setCustomEdges((prev) =>
                            prev.map((item, i) =>
                              i === index ? { ...item, field: event.target.value } : item
                            )
                          )
                        }
                        className="h-9 font-mono text-xs"
                        placeholder="last_output"
                      />
                    </div>
                    <div className="space-y-1">
                      <Label>Operator</Label>
                      <select
                        value={edge.operator}
                        onChange={(event) =>
                          setCustomEdges((prev) =>
                            prev.map((item, i) =>
                              i === index
                                ? { ...item, operator: event.target.value as ConditionOperator }
                                : item
                            )
                          )
                        }
                        className="flex h-9 w-full rounded-md border border-border bg-background px-2 text-xs"
                      >
                        <option value="contains">contains</option>
                        <option value="equals">equals</option>
                        <option value="not_equals">not_equals</option>
                        <option value="not_empty">not_empty</option>
                      </select>
                    </div>
                    <div className="space-y-1">
                      <Label>Value</Label>
                      <Input
                        value={edge.value}
                        disabled={edge.operator === "not_empty"}
                        onChange={(event) =>
                          setCustomEdges((prev) =>
                            prev.map((item, i) =>
                              i === index ? { ...item, value: event.target.value } : item
                            )
                          )
                        }
                        className="h-9 text-xs"
                        placeholder="approved"
                      />
                    </div>
                  </div>
                ) : null}
              </div>
            ))}

            <Button type="button" variant="outline" size="sm" onClick={addCustomEdge}>
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              Add route rule
            </Button>
          </CardContent>
        ) : null}
      </Card>

      {displayError ? (
        <div
          role="alert"
          className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-700 dark:text-red-300"
        >
          {displayError}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-end gap-2">
        {onCancel ? (
          <Button type="button" variant="outline" onClick={onCancel} disabled={submitting}>
            Cancel
          </Button>
        ) : null}
        <Button type="submit" disabled={submitting || ownedAgents.length === 0}>
          {submitting ? "Validating & saving…" : submitLabel}
        </Button>
      </div>
    </form>
  );
}
