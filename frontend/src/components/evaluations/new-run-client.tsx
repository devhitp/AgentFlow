"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Info, Loader2, Play } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiClientError, agentsApi, evaluationsApi } from "@/lib/api-client";
import type { Agent } from "@/types/agent";
import type { EvaluationDataset, EvaluationSuite } from "@/types/evaluation";

export function NewRunClient() {
  const router = useRouter();
  const [agents, setAgents] = useState<Agent[]>([]);
  const [datasets, setDatasets] = useState<EvaluationDataset[]>([]);
  const [suites, setSuites] = useState<EvaluationSuite[]>([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [agentId, setAgentId] = useState("");
  const [datasetId, setDatasetId] = useState("");
  const [suiteId, setSuiteId] = useState("");
  const [label, setLabel] = useState("");
  const idempotencyKeyRef = useRef<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [agentsRes, datasetsRes, suitesRes] = await Promise.all([
        agentsApi.list({ limit: 100 }),
        evaluationsApi.listDatasets(),
        evaluationsApi.listSuites(),
      ]);
      const activeAgents = agentsRes.items.filter((a) => a.is_active);
      setAgents(activeAgents);
      setDatasets(datasetsRes.items);
      setSuites(suitesRes.items);
      if (activeAgents[0]) setAgentId(activeAgents[0].id);
      if (datasetsRes.items[0]) setDatasetId(datasetsRes.items[0].id);
      if (suitesRes.items[0]) setSuiteId(suitesRes.items[0].id);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        router.replace("/login?next=/evaluations/runs/new");
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load evaluation prerequisites.");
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

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!agentId || !datasetId || !suiteId) return;
    setSubmitting(true);
    setError(null);
    const idemKey =
      idempotencyKeyRef.current ??
      `eval-run-${typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36)}`;
    idempotencyKeyRef.current = idemKey;
    try {
      const run = await evaluationsApi.submitRun(
        {
          target_type: "agent",
          target_id: agentId,
          dataset_id: datasetId,
          suite_id: suiteId,
          label: label.trim() || null,
        },
        idemKey
      );
      idempotencyKeyRef.current = null;
      router.push(`/evaluations/runs/${run.id}`);
    } catch (err) {
      // Retain idempotency key across ambiguous network / 5xx failures so retries stay safe;
      // clear only on deterministic 4xx rejections.
      if (err instanceof ApiClientError && err.status >= 400 && err.status < 500) {
        idempotencyKeyRef.current = null;
      }
      setError(err instanceof Error ? err.message : "Failed to enqueue evaluation run.");
      setSubmitting(false);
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
        <h1 className="text-xl font-semibold tracking-tight">Launch Evaluation Run</h1>
        <p className="text-sm text-muted-foreground">
          Captures immutable configuration and dataset snapshots and enqueues an isolated background
          job (HTTP 202).
        </p>
      </div>

      {error ? (
        <Card className="border-red-500/40 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-700 dark:text-red-300">{error}</CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Run Configuration</CardTitle>
          <CardDescription>
            Normal agent execution history is never modified by evaluation runs.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex items-center gap-2 py-8 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              Loading agents, datasets, and suites…
            </div>
          ) : (
            <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="run-agent">Target Agent</Label>
                <select
                  id="run-agent"
                  value={agentId}
                  onChange={(e) => {
                    idempotencyKeyRef.current = null;
                    setAgentId(e.target.value);
                  }}
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                  required
                >
                  {agents.length === 0 ? (
                    <option value="">No active agents available</option>
                  ) : (
                    agents.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name} ({a.provider}:{a.model_name})
                      </option>
                    ))
                  )}
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="run-dataset">Dataset</Label>
                <select
                  id="run-dataset"
                  value={datasetId}
                  onChange={(e) => {
                    idempotencyKeyRef.current = null;
                    setDatasetId(e.target.value);
                  }}
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                  required
                >
                  {datasets.length === 0 ? (
                    <option value="">No datasets available</option>
                  ) : (
                    datasets.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name} (v{d.version}, {d.case_count ?? 0} cases)
                      </option>
                    ))
                  )}
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="run-suite">Evaluation Suite</Label>
                <select
                  id="run-suite"
                  value={suiteId}
                  onChange={(e) => {
                    idempotencyKeyRef.current = null;
                    setSuiteId(e.target.value);
                  }}
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                  required
                >
                  {suites.length === 0 ? (
                    <option value="">No suites available</option>
                  ) : (
                    suites.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} (v{s.version}, {s.evaluators_json.length} evaluators)
                      </option>
                    ))
                  )}
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="run-label">Label (optional)</Label>
                <Input
                  id="run-label"
                  value={label}
                  onChange={(e) => {
                    idempotencyKeyRef.current = null;
                    setLabel(e.target.value);
                  }}
                  placeholder="e.g., phi3-mini baseline prompt v1"
                  maxLength={120}
                />
              </div>

              <div className="flex items-start gap-2 rounded-md border bg-muted/40 p-3 text-xs text-muted-foreground">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>
                  Ensure the background worker (<code className="font-mono">python -m app.worker</code>
                  ) is running to process queued evaluation jobs. Isolated workflow evaluation
                  execution is intentionally deferred to protect durable workflow state.
                </span>
              </div>

              <Button
                type="submit"
                size="sm"
                disabled={submitting || !agentId || !datasetId || !suiteId}
              >
                {submitting ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                Enqueue Evaluation Run
              </Button>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
