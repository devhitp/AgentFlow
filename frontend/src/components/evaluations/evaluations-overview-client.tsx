"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Database,
  FlaskConical,
  GitCompareArrows,
  Layers,
  Loader2,
  Play,
  RefreshCw,
} from "lucide-react";

import { EvalStatusBadge } from "@/components/evaluations/eval-status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiClientError, evaluationsApi } from "@/lib/api-client";
import { formatScorePct, shortHash } from "@/lib/evaluations";
import type { EvaluationRun } from "@/types/evaluation";

export function EvaluationsOverviewClient() {
  const router = useRouter();
  const [runs, setRuns] = useState<EvaluationRun[]>([]);
  const [totalRuns, setTotalRuns] = useState(0);
  const [datasetCount, setDatasetCount] = useState(0);
  const [suiteCount, setSuiteCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [dsRes, suiteRes, runRes] = await Promise.all([
        evaluationsApi.listDatasets(),
        evaluationsApi.listSuites(),
        evaluationsApi.listRuns(),
      ]);
      setDatasetCount(dsRes.total);
      setSuiteCount(suiteRes.total);
      setTotalRuns(runRes.total);
      setRuns(runRes.items);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        router.replace("/login?next=/evaluations");
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load evaluation overview.");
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

  const completedRuns = runs.filter((r) => r.summary_metrics_json !== null);
  const avgPassRate =
    completedRuns.length > 0
      ? completedRuns.reduce((sum, r) => sum + (r.summary_metrics_json?.pass_rate ?? 0), 0) /
        completedRuns.length
      : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Evaluations</h1>
          <p className="text-sm text-muted-foreground">
            Measure agents deterministically with isolated benchmark runs and regression diffs.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => void load()} disabled={loading}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
          <Button variant="outline" size="sm" asChild>
            <Link href="/evaluations/compare">
              <GitCompareArrows className="h-3.5 w-3.5" aria-hidden="true" />
              Compare Runs
            </Link>
          </Button>
          <Button size="sm" asChild>
            <Link href="/evaluations/runs/new">
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              New Run
            </Link>
          </Button>
        </div>
      </div>

      {error ? (
        <Card className="border-red-500/40 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-700 dark:text-red-300">{error}</CardContent>
        </Card>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-1.5 text-xs">
              <Database className="h-3.5 w-3.5" aria-hidden="true" />
              Datasets
            </CardDescription>
            <CardTitle className="text-2xl">{loading ? "—" : datasetCount}</CardTitle>
          </CardHeader>
          <CardContent>
            <Link
              href="/evaluations/datasets"
              className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
            >
              Manage datasets <ArrowRight className="h-3 w-3" aria-hidden="true" />
            </Link>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-1.5 text-xs">
              <Layers className="h-3.5 w-3.5" aria-hidden="true" />
              Suites
            </CardDescription>
            <CardTitle className="text-2xl">{loading ? "—" : suiteCount}</CardTitle>
          </CardHeader>
          <CardContent>
            <Link
              href="/evaluations/suites"
              className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
            >
              Configure suites <ArrowRight className="h-3 w-3" aria-hidden="true" />
            </Link>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-1.5 text-xs">
              <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
              Total Runs
            </CardDescription>
            <CardTitle className="text-2xl">{loading ? "—" : totalRuns}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Isolated from normal execution history
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="text-xs">Avg Pass Rate</CardDescription>
            <CardTitle className="text-2xl">
              {loading ? "—" : formatScorePct(avgPassRate)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            {totalRuns > runs.length
              ? `Across ${completedRuns.length} of latest ${runs.length} run(s) with metrics`
              : `Across ${completedRuns.length} run(s) with metrics`}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Recent Evaluation Runs</CardTitle>
          <CardDescription>
            Run the worker (<code className="text-xs">python -m app.worker</code>) to execute
            queued benchmark runs.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex items-center gap-2 py-8 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              Loading evaluation runs…
            </div>
          ) : runs.length === 0 ? (
            <div className="space-y-3 py-8 text-center">
              <p className="text-sm text-muted-foreground">
                No evaluation runs yet. Create a dataset and suite, then launch your first run.
              </p>
              <div className="flex justify-center gap-2">
                <Button variant="outline" size="sm" asChild>
                  <Link href="/evaluations/datasets">Create Dataset</Link>
                </Button>
                <Button variant="outline" size="sm" asChild>
                  <Link href="/evaluations/suites">Create Suite</Link>
                </Button>
              </div>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b text-xs text-muted-foreground">
                    <th className="py-2 pr-4 font-medium">Run</th>
                    <th className="py-2 pr-4 font-medium">Status</th>
                    <th className="py-2 pr-4 font-medium">Pass Rate</th>
                    <th className="py-2 pr-4 font-medium">Cases</th>
                    <th className="py-2 pr-4 font-medium">Snapshot</th>
                    <th className="py-2 text-right font-medium">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {runs.map((run) => (
                    <tr key={run.id}>
                      <td className="py-3 pr-4">
                        <div className="font-medium">{run.label || `Run ${run.id.slice(0, 8)}`}</div>
                        <div className="text-xs text-muted-foreground">
                          {new Date(run.created_at).toLocaleString()}
                        </div>
                      </td>
                      <td className="py-3 pr-4">
                        <EvalStatusBadge status={run.status} />
                      </td>
                      <td className="py-3 pr-4 tabular-nums">
                        {formatScorePct(run.summary_metrics_json?.pass_rate)}
                      </td>
                      <td className="py-3 pr-4 text-xs tabular-nums">
                        {run.passed_cases}✓ / {run.failed_cases}✗ / {run.error_cases}! of{" "}
                        {run.total_cases}
                      </td>
                      <td className="py-3 pr-4 font-mono text-xs text-muted-foreground">
                        {shortHash(run.config_hash)}
                      </td>
                      <td className="py-3 text-right">
                        <Button variant="ghost" size="sm" asChild>
                          <Link href={`/evaluations/runs/${run.id}`}>Inspect</Link>
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
