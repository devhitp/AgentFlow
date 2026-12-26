"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, ArrowLeft, Loader2, Plus, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ApiClientError, evaluationsApi, providersApi } from "@/lib/api-client";
import type { EvaluationSuite, EvaluatorConfig, EvaluatorMeta } from "@/types/evaluation";

interface DraftEvaluatorState {
  enabled: boolean;
  weight: string;
  required: boolean;
  configText: string;
}

export function SuitesClient() {
  const router = useRouter();
  const [suites, setSuites] = useState<EvaluationSuite[]>([]);
  const [evaluators, setEvaluators] = useState<EvaluatorMeta[]>([]);
  const [ollamaModels, setOllamaModels] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [drafts, setDrafts] = useState<Record<string, DraftEvaluatorState>>({});
  const [minCaseScore, setMinCaseScore] = useState("0.5");
  const [minPassRate, setMinPassRate] = useState("0.8");
  const [maxRegressionDrop, setMaxRegressionDrop] = useState("0.05");
  const [onJudgeError, setOnJudgeError] = useState<"error" | "skip">("error");

  const [judgeModel, setJudgeModel] = useState("");
  const [judgeTemperature, setJudgeTemperature] = useState("0.0");
  const [judgeMaxTokens, setJudgeMaxTokens] = useState("512");

  const load = useCallback(async () => {
    setError(null);
    try {
      const [suitesRes, evalsRes] = await Promise.all([
        evaluationsApi.listSuites(),
        evaluationsApi.listEvaluators(),
      ]);
      const agentEvaluators = evalsRes.items.filter(
        (ev) => ev.evaluator_type !== "workflow_status" && ev.evaluator_type !== "workflow_reliability"
      );
      setSuites(suitesRes.items);
      setEvaluators(agentEvaluators);
      setDrafts((prev) => {
        if (Object.keys(prev).length > 0) return prev;
        const init: Record<string, DraftEvaluatorState> = {};
        for (const ev of agentEvaluators) {
          init[ev.evaluator_type] = {
            enabled: ev.evaluator_type === "exact_match",
            weight: "1",
            required: false,
            configText: "",
          };
        }
        return init;
      });
      try {
        const modelsRes = await providersApi.ollamaModels();
        setOllamaModels(modelsRes.models.map((m) => m.name));
      } catch {
        setOllamaModels([]);
      }
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        router.replace("/login?next=/evaluations/suites");
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load evaluation suites.");
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    let active = true;
    const run = async () => {
      if (!active) return;
      await load();
    };
    void run();
    return () => {
      active = false;
    };
  }, [load]);

  const updateDraft = (type: string, patch: Partial<DraftEvaluatorState>) => {
    setDrafts((prev) => {
      const current = prev[type] ?? {
        enabled: false,
        weight: "1",
        required: false,
        configText: "",
      };
      return {
        ...prev,
        [type]: {
          ...current,
          ...patch,
        },
      };
    });
  };

  const judgeEnabled = Boolean(drafts["llm_judge"]?.enabled);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setError(null);

    const selected: EvaluatorConfig[] = [];
    for (const ev of evaluators) {
      const d = drafts[ev.evaluator_type];
      if (!d?.enabled) continue;
      const weight = Number(d.weight);
      if (!Number.isFinite(weight) || weight <= 0 || weight > 10) {
        setError(`Weight for '${ev.evaluator_type}' must be between 0 and 10.`);
        return;
      }
      let config: Record<string, unknown> = {};
      if (d.configText.trim()) {
        try {
          const parsed = JSON.parse(d.configText);
          if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
            setError(`Config for '${ev.evaluator_type}' must be a JSON object.`);
            return;
          }
          config = parsed as Record<string, unknown>;
        } catch {
          setError(`Invalid JSON config for '${ev.evaluator_type}'.`);
          return;
        }
      }
      selected.push({
        evaluator_type: ev.evaluator_type,
        weight,
        enabled: true,
        required: d.required,
        config,
      });
    }

    if (selected.length === 0) {
      setError("Enable at least one evaluator.");
      return;
    }

    if (judgeEnabled && !judgeModel.trim()) {
      setError("Select or enter an Ollama judge model when 'llm_judge' is enabled.");
      return;
    }

    setCreating(true);
    try {
      await evaluationsApi.createSuite({
        name: name.trim(),
        description: description.trim() || null,
        evaluators: selected,
        thresholds: {
          min_case_score: Number(minCaseScore),
          min_pass_rate: Number(minPassRate),
          max_regression_drop: Number(maxRegressionDrop),
          on_judge_error: onJudgeError,
        },
        judge_provider: judgeEnabled ? "ollama" : null,
        judge_model: judgeEnabled ? judgeModel.trim() : null,
        judge_temperature: judgeEnabled ? Number(judgeTemperature) : null,
        judge_max_tokens: judgeEnabled ? Number(judgeMaxTokens) : null,
      });
      setName("");
      setDescription("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create suite.");
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (suiteId: string, suiteName: string) => {
    if (deletingId) return;
    if (
      typeof window !== "undefined" &&
      !window.confirm(`Delete suite "${suiteName}"? Historical evaluation runs will be preserved.`)
    ) {
      return;
    }
    setDeletingId(suiteId);
    setError(null);
    try {
      await evaluationsApi.deleteSuite(suiteId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete suite.");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <Button variant="ghost" size="sm" className="mb-1 -ml-2" asChild>
          <Link href="/evaluations">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Evaluations
          </Link>
        </Button>
        <h1 className="text-xl font-semibold tracking-tight">Evaluation Suites</h1>
        <p className="text-sm text-muted-foreground">
          Configure deterministic evaluators, pass thresholds, and an optional local Ollama judge.
        </p>
      </div>

      {error ? (
        <Card className="border-red-500/40 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-700 dark:text-red-300">{error}</CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">New Evaluation Suite</CardTitle>
          <CardDescription>
            Evaluators are allowlisted server-side (no arbitrary code or unbounded regex).
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleCreate(e)} className="space-y-5">
            <div className="grid gap-4 md:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="suite-name">Name</Label>
                <Input
                  id="suite-name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g., Core Deterministic Checks"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="suite-desc">Description</Label>
                <Input
                  id="suite-desc"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Optional suite description"
                />
              </div>
            </div>

            <div className="space-y-2">
              <Label>Evaluators</Label>
              <div className="grid gap-2 md:grid-cols-2">
                {evaluators.map((ev) => {
                  const d = drafts[ev.evaluator_type] ?? {
                    enabled: false,
                    weight: "1",
                    required: false,
                    configText: "",
                  };
                  return (
                    <div
                      key={ev.evaluator_type}
                      className={`space-y-2 rounded-md border p-3 ${
                        d.enabled ? "border-primary/50 bg-primary/5" : ""
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <label className="flex cursor-pointer items-center gap-2 text-sm font-medium">
                          <input
                            type="checkbox"
                            checked={d.enabled}
                            onChange={(e) =>
                              updateDraft(ev.evaluator_type, { enabled: e.target.checked })
                            }
                          />
                          <span className="font-mono text-xs">{ev.evaluator_type}</span>
                        </label>
                        <Badge variant="outline" className="text-[10px]">
                          {ev.requires_judge ? "judge" : "deterministic"}
                        </Badge>
                      </div>
                      <p className="text-xs text-muted-foreground">{ev.description}</p>
                      {d.enabled ? (
                        <div className="space-y-2 pt-1">
                          <div className="flex items-center gap-3">
                            <div className="flex items-center gap-1.5">
                              <Label htmlFor={`w-${ev.evaluator_type}`} className="text-xs">
                                Weight
                              </Label>
                              <Input
                                id={`w-${ev.evaluator_type}`}
                                type="number"
                                step="0.1"
                                min="0.1"
                                max="10"
                                className="h-7 w-20 text-xs"
                                value={d.weight}
                                onChange={(e) =>
                                  updateDraft(ev.evaluator_type, { weight: e.target.value })
                                }
                              />
                            </div>
                            <label className="flex cursor-pointer items-center gap-1.5 text-xs">
                              <input
                                type="checkbox"
                                checked={d.required}
                                onChange={(e) =>
                                  updateDraft(ev.evaluator_type, { required: e.target.checked })
                                }
                              />
                              Required
                            </label>
                          </div>
                          <div className="space-y-1">
                            <Label htmlFor={`cfg-${ev.evaluator_type}`} className="text-xs">
                              Config JSON (optional)
                            </Label>
                            <Textarea
                              id={`cfg-${ev.evaluator_type}`}
                              rows={2}
                              className="font-mono text-xs"
                              placeholder="{}"
                              value={d.configText}
                              onChange={(e) =>
                                updateDraft(ev.evaluator_type, { configText: e.target.value })
                              }
                            />
                          </div>
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </div>

            {judgeEnabled ? (
              <div className="space-y-3 rounded-md border border-amber-500/40 bg-amber-500/5 p-4">
                <div className="flex items-start gap-2 text-xs text-amber-800 dark:text-amber-300">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>
                    LLM-as-a-Judge uses local Ollama with strict JSON output. Using the same model
                    as the target agent triggers a <strong>self-judged</strong> warning on results.
                  </span>
                </div>
                <div className="grid gap-3 md:grid-cols-3">
                  <div className="space-y-1.5">
                    <Label htmlFor="judge-model">Ollama Judge Model</Label>
                    <Input
                      id="judge-model"
                      list="ollama-judge-models"
                      value={judgeModel}
                      onChange={(e) => setJudgeModel(e.target.value)}
                      placeholder={ollamaModels[0] ?? "phi3:mini"}
                      required={judgeEnabled}
                    />
                    <datalist id="ollama-judge-models">
                      {ollamaModels.map((m) => (
                        <option key={m} value={m} />
                      ))}
                    </datalist>
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="judge-temp">Temperature</Label>
                    <Input
                      id="judge-temp"
                      type="number"
                      step="0.1"
                      min="0"
                      max="2"
                      value={judgeTemperature}
                      onChange={(e) => setJudgeTemperature(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="judge-max-tokens">Max Tokens</Label>
                    <Input
                      id="judge-max-tokens"
                      type="number"
                      min="64"
                      max="4096"
                      value={judgeMaxTokens}
                      onChange={(e) => setJudgeMaxTokens(e.target.value)}
                    />
                  </div>
                </div>
              </div>
            ) : null}

            <div className="grid gap-3 md:grid-cols-4">
              <div className="space-y-1.5">
                <Label htmlFor="th-case">Min Case Score</Label>
                <Input
                  id="th-case"
                  type="number"
                  step="0.05"
                  min="0"
                  max="1"
                  value={minCaseScore}
                  onChange={(e) => setMinCaseScore(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="th-pass">Min Pass Rate</Label>
                <Input
                  id="th-pass"
                  type="number"
                  step="0.05"
                  min="0"
                  max="1"
                  value={minPassRate}
                  onChange={(e) => setMinPassRate(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="th-drop">Max Regression Drop</Label>
                <Input
                  id="th-drop"
                  type="number"
                  step="0.01"
                  min="0"
                  max="1"
                  value={maxRegressionDrop}
                  onChange={(e) => setMaxRegressionDrop(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="th-judge-err">On Judge Error</Label>
                <select
                  id="th-judge-err"
                  value={onJudgeError}
                  onChange={(e) => setOnJudgeError(e.target.value as "error" | "skip")}
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                >
                  <option value="error">Mark case error</option>
                  <option value="skip">Skip judge</option>
                </select>
              </div>
            </div>

            <Button type="submit" size="sm" disabled={creating || !name.trim()}>
              {creating ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              Create Suite
            </Button>
          </form>
        </CardContent>
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        {loading ? (
          <div className="flex items-center gap-2 py-8 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            Loading suites…
          </div>
        ) : suites.length === 0 ? (
          <Card className="md:col-span-2">
            <CardContent className="py-10 text-center text-sm text-muted-foreground">
              No evaluation suites created yet.
            </CardContent>
          </Card>
        ) : (
          suites.map((suite) => (
            <Card key={suite.id}>
              <CardHeader className="flex flex-row items-start justify-between gap-2 pb-2">
                <div>
                  <CardTitle className="text-base">{suite.name}</CardTitle>
                  <CardDescription className="text-xs">
                    v{suite.version} · {suite.evaluators_json.length} evaluator(s)
                    {suite.judge_model ? ` · Judge: ${suite.judge_model}` : ""}
                  </CardDescription>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Delete ${suite.name}`}
                  disabled={deletingId === suite.id}
                  onClick={() => void handleDelete(suite.id, suite.name)}
                >
                  {deletingId === suite.id ? (
                    <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                  ) : (
                    <Trash2 className="h-4 w-4 text-muted-foreground hover:text-destructive" />
                  )}
                </Button>
              </CardHeader>
              <CardContent className="space-y-2">
                {suite.description ? (
                  <p className="text-xs text-muted-foreground">{suite.description}</p>
                ) : null}
                <div className="flex flex-wrap gap-1.5">
                  {suite.evaluators_json.map((ev, idx) => (
                    <Badge key={`${ev.evaluator_type}-${idx}`} variant="outline" className="text-[10px]">
                      {ev.name ?? ev.evaluator_type} (w:{ev.weight ?? 1})
                    </Badge>
                  ))}
                </div>
              </CardContent>
            </Card>
          ))
        )}
      </div>
    </div>
  );
}
