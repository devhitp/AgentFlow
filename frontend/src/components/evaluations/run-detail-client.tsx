"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  ChevronDown,
  ChevronRight,
  GitCompare,
  Loader2,
  RefreshCw,
  Square,
} from "lucide-react";

import { EvalStatusBadge } from "@/components/evaluations/eval-status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiClientError, evaluationsApi } from "@/lib/api-client";
import { formatScorePct, isTerminalEvalRunStatus, shortHash } from "@/lib/evaluations";
import type { EvaluationCaseResult, EvaluationJob, EvaluationRun } from "@/types/evaluation";

export function RunDetailClient({ runId }: { runId: string }) {
  const router = useRouter();
  const [run, setRun] = useState<EvaluationRun | null>(null);
  const [results, setResults] = useState<EvaluationCaseResult[]>([]);
  const [job, setJob] = useState<EvaluationJob | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(true);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mountedRef = useRef(true);
  const reqSeqRef = useRef(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const load = useCallback(async () => {
    const seq = ++reqSeqRef.current;
    try {
      const [runData, resultsData, jobData] = await Promise.all([
        evaluationsApi.getRun(runId),
        evaluationsApi.listRunResults(runId),
        evaluationsApi.getRunJob(runId).catch(() => null),
      ]);
      if (!mountedRef.current || seq !== reqSeqRef.current) return;
      setRun(runData);
      setResults(resultsData.items);
      setJob(jobData);
      setError(null);
    } catch (err) {
      if (!mountedRef.current || seq !== reqSeqRef.current) return;
      if (err instanceof ApiClientError && err.status === 401) {
        router.replace(`/login?next=/evaluations/runs/${runId}`);
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load evaluation run.");
    } finally {
      if (mountedRef.current && seq === reqSeqRef.current) {
        setLoading(false);
      }
    }
  }, [runId, router]);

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

  const runStatus = run?.status;
  useEffect(() => {
    if (!runStatus || isTerminalEvalRunStatus(runStatus)) return;
    const id = window.setInterval(() => {
      void load();
    }, 2000);
    return () => window.clearInterval(id);
  }, [runStatus, load]);

  const handleCancel = async () => {
    setCancelling(true);
    try {
      await evaluationsApi.cancelRun(runId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to cancel run.");
    } finally {
      setCancelling(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center gap-2 py-12 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        Loading evaluation run…
      </div>
    );
  }

  if (!run) {
    return (
      <Card className="border-red-500/40 bg-red-500/5">
        <CardContent className="p-6 text-sm text-red-700 dark:text-red-300">
          {error ?? "Evaluation run not found."}
        </CardContent>
      </Card>
    );
  }

  const metrics = run.summary_metrics_json;
  const pct =
    run.total_cases > 0 ? Math.min(100, Math.round((run.completed_cases / run.total_cases) * 100)) : 0;
  const active = !isTerminalEvalRunStatus(run.status);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Button variant="ghost" size="sm" className="mb-1 -ml-2" asChild>
            <Link href="/evaluations">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Evaluations
            </Link>
          </Button>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-semibold tracking-tight">
              {run.label ?? `Run ${run.id.slice(0, 8)}`}
            </h1>
            <EvalStatusBadge status={run.status} />
          </div>
          <p className="font-mono text-xs text-muted-foreground">
            {run.id} · {run.target_type}:{run.target_id.slice(0, 8)}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link href={`/evaluations/compare?baseline=${run.id}`}>
              <GitCompare className="h-3.5 w-3.5" aria-hidden="true" />
              Compare
            </Link>
          </Button>
          {active ? (
            <Button
              variant="outline"
              size="sm"
              disabled={cancelling}
              onClick={() => void handleCancel()}
            >
              {cancelling ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Square className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              Cancel
            </Button>
          ) : null}
          <Button variant="outline" size="sm" onClick={() => void load()}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
        </div>
      </div>

      {error ? (
        <Card className="border-red-500/40 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-700 dark:text-red-300">{error}</CardContent>
        </Card>
      ) : null}

      {run.error_message ? (
        <Card className="border-red-500/40 bg-red-500/5">
          <CardContent className="p-4 text-xs text-red-700 dark:text-red-300">
            <span className="font-mono font-medium">{run.error_code ?? "error"}:</span>{" "}
            {run.error_message}
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardContent className="space-y-2 p-4">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>
              Progress: {run.completed_cases} / {run.total_cases} cases ({run.passed_cases} passed,{" "}
              {run.failed_cases} failed, {run.error_cases} errors)
            </span>
            <span className="font-mono">{pct}%</span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
            <div className="h-full bg-primary transition-all" style={{ width: `${pct}%` }} />
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-3 md:grid-cols-4">
        <Card>
          <CardHeader className="pb-1">
            <CardDescription className="text-xs">Pass Rate</CardDescription>
            <CardTitle className="text-2xl tabular-nums">
              {metrics ? formatScorePct(metrics.pass_rate) : "—"}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-1">
            <CardDescription className="text-xs">Avg Overall Score</CardDescription>
            <CardTitle className="text-2xl tabular-nums">
              {metrics ? formatScorePct(metrics.avg_overall_score) : "—"}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-1">
            <CardDescription className="text-xs">Latency p50 / p95</CardDescription>
            <CardTitle className="text-xl tabular-nums">
              {metrics ? `${metrics.latency_ms.p50} / ${metrics.latency_ms.p95} ms` : "—"}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-1">
            <CardDescription className="text-xs">Tokens (Prompt / Comp)</CardDescription>
            <CardTitle className="text-xl tabular-nums">
              {metrics
                ? `${metrics.tokens.total_prompt} / ${metrics.tokens.total_completion}`
                : "—"}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Snapshot &amp; Reproducibility</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Config Hash</span>
              <span className="font-mono">{shortHash(run.config_hash)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Data Hash</span>
              <span className="font-mono">{shortHash(run.data_hash)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Reproducibility</span>
              <Badge variant="outline" className="text-[10px]">
                {run.snapshot_meta_json?.reproducibility_level ?? "unknown"}
              </Badge>
            </div>
            {run.snapshot_meta_json?.limitations?.length ? (
              <ul className="list-disc space-y-1 pl-4 pt-1 text-[11px] text-muted-foreground">
                {run.snapshot_meta_json.limitations.map((item, i) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Queue Job</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {job ? (
              <>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">Status</span>
                  <EvalStatusBadge status={job.status} />
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Attempts</span>
                  <span className="font-mono">
                    {job.attempt_count} / {job.max_attempts}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Worker</span>
                  <span className="font-mono">{job.worker_id ?? "—"}</span>
                </div>
                {job.last_error_message ? (
                  <p className="text-red-600 dark:text-red-400">
                    {job.last_error_code}: {job.last_error_message}
                  </p>
                ) : null}
              </>
            ) : (
              <p className="text-muted-foreground">Job record unavailable.</p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Case Results ({results.length})</CardTitle>
          <CardDescription>Click a case to inspect evaluator evidence and traces.</CardDescription>
        </CardHeader>
        <CardContent>
          {results.length === 0 ? (
            <p className="py-8 text-center text-sm text-muted-foreground">
              {active ? "Waiting for worker to process cases…" : "No case results recorded."}
            </p>
          ) : (
            <div className="space-y-2">
              {results.map((r) => {
                const isOpen = Boolean(expanded[r.id]);
                return (
                  <div key={r.id} className="rounded-md border">
                    <button
                      type="button"
                      aria-expanded={isOpen}
                      onClick={() => setExpanded((p) => ({ ...p, [r.id]: !p[r.id] }))}
                      className="flex w-full items-center justify-between gap-3 p-3 text-left hover:bg-muted/40"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        {isOpen ? (
                          <ChevronDown className="h-3.5 w-3.5 shrink-0" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5 shrink-0" />
                        )}
                        <span className="font-mono text-xs font-medium">{r.case_key}</span>
                        <EvalStatusBadge status={r.status} />
                        {r.category ? (
                          <Badge variant="outline" className="text-[10px]">
                            {r.category}
                          </Badge>
                        ) : null}
                        {r.judge_results_json?.self_judged ? (
                          <Badge
                            variant="outline"
                            className="border-amber-500/40 bg-amber-500/10 text-[10px] text-amber-700 dark:text-amber-300"
                          >
                            <AlertTriangle className="mr-1 h-2.5 w-2.5" />
                            self-judged
                          </Badge>
                        ) : null}
                      </div>
                      <div className="flex shrink-0 items-center gap-3 text-xs text-muted-foreground tabular-nums">
                        <span>{formatScorePct(r.overall_score)}</span>
                        <span>{r.duration_ms !== null ? `${r.duration_ms} ms` : "—"}</span>
                      </div>
                    </button>
                    {isOpen ? (
                      <div className="space-y-3 border-t bg-muted/20 p-3 text-xs">
                        <div className="grid gap-3 md:grid-cols-2">
                          <div>
                            <p className="mb-1 font-medium text-muted-foreground">Input</p>
                            <pre className="whitespace-pre-wrap rounded border bg-background p-2 font-mono text-[11px]">
                              {r.input_message}
                            </pre>
                          </div>
                          <div>
                            <p className="mb-1 font-medium text-muted-foreground">Actual Output</p>
                            <pre className="whitespace-pre-wrap rounded border bg-background p-2 font-mono text-[11px]">
                              {r.actual_output ?? (r.error_message ? `[${r.error_code}] ${r.error_message}` : "—")}
                            </pre>
                          </div>
                        </div>

                        {r.expected_snapshot_json?.expected_output ? (
                          <div>
                            <p className="mb-1 font-medium text-muted-foreground">
                              Expected Output (snapshot)
                            </p>
                            <pre className="whitespace-pre-wrap rounded border bg-background p-2 font-mono text-[11px]">
                              {String(r.expected_snapshot_json.expected_output)}
                            </pre>
                          </div>
                        ) : null}

                        {r.evaluator_results_json?.length ? (
                          <div className="space-y-1.5">
                            <p className="font-medium text-muted-foreground">Evaluators</p>
                            {r.evaluator_results_json.map((ev, idx) => (
                              <div
                                key={`${ev.evaluator_name}-${idx}`}
                                className="rounded border bg-background p-2"
                              >
                                <div className="flex items-center justify-between gap-2">
                                  <div className="flex items-center gap-2">
                                    <span className="font-mono font-medium">
                                      {ev.evaluator_name}
                                    </span>
                                    <EvalStatusBadge status={ev.status} />
                                  </div>
                                  <span className="tabular-nums">
                                    {formatScorePct(ev.score)}
                                  </span>
                                </div>
                                <p className="mt-1 text-muted-foreground">{ev.reason}</p>
                              </div>
                            ))}
                          </div>
                        ) : null}

                        {r.judge_results_json ? (
                          <div className="rounded border bg-background p-2">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium">
                                LLM Judge ({r.judge_results_json.model_name ?? "—"})
                              </span>
                              <EvalStatusBadge status={r.judge_results_json.status} />
                            </div>
                            {r.judge_results_json.reasoning ? (
                              <p className="mt-1 text-muted-foreground">
                                {r.judge_results_json.reasoning}
                              </p>
                            ) : null}
                            {r.judge_results_json.error_message ? (
                              <p className="mt-1 text-red-600 dark:text-red-400">
                                {r.judge_results_json.error_code}:{" "}
                                {r.judge_results_json.error_message}
                              </p>
                            ) : null}
                          </div>
                        ) : null}

                        {r.tool_calls_json?.length ? (
                          <div>
                            <p className="mb-1 font-medium text-muted-foreground">
                              Tool Calls ({r.tool_calls_json.length})
                            </p>
                            <pre className="overflow-x-auto rounded border bg-background p-2 font-mono text-[11px]">
                              {JSON.stringify(r.tool_calls_json, null, 2)}
                            </pre>
                          </div>
                        ) : null}
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
