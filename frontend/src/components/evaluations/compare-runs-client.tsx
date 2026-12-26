"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, ArrowLeft, GitCompare, Loader2 } from "lucide-react";

import { EvalStatusBadge } from "@/components/evaluations/eval-status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { ApiClientError, evaluationsApi } from "@/lib/api-client";
import {
  formatPassRateDelta,
  formatScorePct,
  formatSignedDelta,
  shortHash,
} from "@/lib/evaluations";
import type { EvaluationRun, RunComparisonResponse } from "@/types/evaluation";

export function CompareRunsClient() {
  const router = useRouter();
  const [runs, setRuns] = useState<EvaluationRun[]>([]);
  const [totalRuns, setTotalRuns] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [baselineId, setBaselineId] = useState("");
  const [candidateId, setCandidateId] = useState("");
  const [comparison, setComparison] = useState<RunComparisonResponse | null>(null);
  const [filter, setFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadRuns = useCallback(async () => {
    try {
      const res = await evaluationsApi.listRuns({ limit: 50, offset: 0 });
      const items = [...res.items];
      const knownIds = new Set(items.map((r) => r.id));
      const params = new URLSearchParams(window.location.search);
      const bParam = params.get("baseline");
      const cParam = params.get("candidate");

      // Fetch deep-linked runs directly if older than the initial 50-item page.
      for (const deepId of [bParam, cParam]) {
        if (deepId && !knownIds.has(deepId)) {
          try {
            const fetched = await evaluationsApi.getRun(deepId);
            items.unshift(fetched);
            knownIds.add(fetched.id);
          } catch {
            // Keep graceful selection behavior if the ID does not exist or is unauthorized.
          }
        }
      }

      setRuns(items);
      setTotalRuns(res.total);
      const selectedBaseline =
        bParam && knownIds.has(bParam)
          ? bParam
          : items[1]?.id ?? items[0]?.id ?? "";
      setBaselineId(selectedBaseline);
      if (cParam && knownIds.has(cParam)) {
        setCandidateId(cParam);
      } else if (items[0] && items[0].id !== selectedBaseline) {
        setCandidateId(items[0].id);
      } else if (items[1] && items[1].id !== selectedBaseline) {
        setCandidateId(items[1].id);
      }
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        router.replace("/login?next=/evaluations/compare");
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load evaluation runs.");
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    let active = true;
    const run = async () => {
      if (!active) return;
      await loadRuns();
    };
    void run();
    return () => {
      active = false;
    };
  }, [loadRuns]);

  const handleLoadMoreRuns = async () => {
    setLoadingMore(true);
    try {
      const res = await evaluationsApi.listRuns({ limit: 50, offset: runs.length });
      setTotalRuns(res.total);
      setRuns((prev) => {
        const seen = new Set(prev.map((r) => r.id));
        return [...prev, ...res.items.filter((r) => !seen.has(r.id))];
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load more runs.");
    } finally {
      setLoadingMore(false);
    }
  };

  const handleCompare = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!baselineId || !candidateId) return;
    if (baselineId === candidateId) {
      setError("Select two different evaluation runs to compare.");
      return;
    }
    setComparing(true);
    setError(null);
    try {
      const res = await evaluationsApi.compareRuns({
        baseline_run_id: baselineId,
        candidate_run_id: candidateId,
      });
      setComparison(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed.");
    } finally {
      setComparing(false);
    }
  };

  const visibleCases = comparison
    ? comparison.cases.filter((c) => filter === "all" || c.change === filter)
    : [];

  return (
    <div className="space-y-6">
      <div>
        <Button variant="ghost" size="sm" className="mb-1 -ml-2" asChild>
          <Link href="/evaluations">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Evaluations
          </Link>
        </Button>
        <h1 className="text-xl font-semibold tracking-tight">Compare Evaluation Runs</h1>
        <p className="text-sm text-muted-foreground">
          Detect regressions, score deltas, latency shifts, and snapshot compatibility warnings.
        </p>
      </div>

      {error ? (
        <Card className="border-red-500/40 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-700 dark:text-red-300">{error}</CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Select Runs</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex items-center gap-2 py-4 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              Loading runs…
            </div>
          ) : (
            <form
              onSubmit={(e) => void handleCompare(e)}
              className="grid items-end gap-4 md:grid-cols-3"
            >
              <div className="space-y-1.5">
                <Label htmlFor="cmp-base">Baseline Run</Label>
                <select
                  id="cmp-base"
                  value={baselineId}
                  onChange={(e) => setBaselineId(e.target.value)}
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                  required
                >
                  <option value="">Select baseline…</option>
                  {runs.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.label ?? r.id.slice(0, 8)} ({r.status})
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="cmp-cand">Candidate Run</Label>
                <select
                  id="cmp-cand"
                  value={candidateId}
                  onChange={(e) => setCandidateId(e.target.value)}
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                  required
                >
                  <option value="">Select candidate…</option>
                  {runs.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.label ?? r.id.slice(0, 8)} ({r.status})
                    </option>
                  ))}
                </select>
              </div>
              <Button
                type="submit"
                size="sm"
                disabled={comparing || !baselineId || !candidateId || baselineId === candidateId}
              >
                {comparing ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <GitCompare className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                Compare Runs
              </Button>
            </form>
          )}
          {!loading && runs.length < totalRuns ? (
            <div className="mt-3 flex items-center justify-between text-xs text-muted-foreground">
              <span>
                Showing {runs.length} of {totalRuns} runs.
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={loadingMore}
                onClick={() => void handleLoadMoreRuns()}
              >
                {loadingMore ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : null}
                Load more runs
              </Button>
            </div>
          ) : null}
          {!loading && baselineId && candidateId && baselineId === candidateId ? (
            <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">
              Baseline and candidate must be two different runs.
            </p>
          ) : null}
        </CardContent>
      </Card>

      {comparison ? (
        <div className="space-y-4">
          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
              <div className="flex items-center gap-2">
                <span className="text-sm font-medium">Verdict:</span>
                <EvalStatusBadge status={comparison.verdict} />
                <span className="text-xs text-muted-foreground">
                  {comparison.shared_cases} shared case(s) · config{" "}
                  <span className="font-mono">{shortHash(comparison.baseline_config_hash)}</span> →{" "}
                  <span className="font-mono">{shortHash(comparison.candidate_config_hash)}</span>
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <Badge variant="outline" className="text-[10px]">
                  regressed: {comparison.counts.regressed}
                </Badge>
                <Badge variant="outline" className="text-[10px]">
                  improved: {comparison.counts.improved}
                </Badge>
                <Badge variant="outline" className="text-[10px]">
                  unchanged: {comparison.counts.unchanged}
                </Badge>
              </div>
            </CardContent>
          </Card>

          {comparison.warnings.length > 0 ? (
            <Card className="border-amber-500/40 bg-amber-500/5">
              <CardContent className="space-y-1 p-4 text-xs text-amber-800 dark:text-amber-300">
                {comparison.warnings.map((w, idx) => (
                  <div key={idx} className="flex items-start gap-2">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>{w}</span>
                  </div>
                ))}
              </CardContent>
            </Card>
          ) : null}

          <div className="grid gap-3 md:grid-cols-4">
            <Card>
              <CardHeader className="pb-1">
                <CardDescription className="text-xs">Pass Rate Δ</CardDescription>
                <CardTitle className="text-xl tabular-nums">
                  {formatPassRateDelta(comparison.deltas.pass_rate)}
                </CardTitle>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="pb-1">
                <CardDescription className="text-xs">Avg Score Δ</CardDescription>
                <CardTitle className="text-xl tabular-nums">
                  {formatPassRateDelta(comparison.deltas.avg_overall_score)}
                </CardTitle>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="pb-1">
                <CardDescription className="text-xs">p50 / p95 Latency Δ</CardDescription>
                <CardTitle className="text-lg tabular-nums">
                  {formatSignedDelta(comparison.deltas.p50_latency_ms, " ms")} /{" "}
                  {formatSignedDelta(comparison.deltas.p95_latency_ms, " ms")}
                </CardTitle>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="pb-1">
                <CardDescription className="text-xs">Avg Tokens / Case Δ</CardDescription>
                <CardTitle className="text-xl tabular-nums">
                  {formatSignedDelta(comparison.deltas.avg_tokens_per_case)}
                </CardTitle>
              </CardHeader>
            </Card>
          </div>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between gap-2 pb-2">
              <CardTitle className="text-base">Case-Level Diff</CardTitle>
              <select
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                aria-label="Filter case changes"
                className="h-8 rounded-md border border-input bg-background px-2 text-xs"
              >
                <option value="all">All ({comparison.cases.length})</option>
                <option value="regressed">Regressed ({comparison.counts.regressed})</option>
                <option value="improved">Improved ({comparison.counts.improved})</option>
                <option value="error_changed">
                  Error changed ({comparison.counts.error_changed})
                </option>
                <option value="error_unchanged">
                  Persistent error ({comparison.counts.error_unchanged ?? 0})
                </option>
                <option value="unchanged">Unchanged ({comparison.counts.unchanged})</option>
              </select>
            </CardHeader>
            <CardContent>
              {visibleCases.length === 0 ? (
                <p className="py-6 text-center text-xs text-muted-foreground">
                  No cases match the selected filter.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b text-muted-foreground">
                      <tr>
                        <th className="py-2 pr-3 font-medium">Case Key</th>
                        <th className="py-2 pr-3 font-medium">Change</th>
                        <th className="py-2 pr-3 font-medium">Baseline</th>
                        <th className="py-2 pr-3 font-medium">Candidate</th>
                        <th className="py-2 pr-3 font-medium">Score Δ</th>
                        <th className="py-2 font-medium">Latency Δ</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {visibleCases.map((c) => (
                        <tr key={c.case_key}>
                          <td className="py-2 pr-3 font-mono">{c.case_key}</td>
                          <td className="py-2 pr-3">
                            <EvalStatusBadge status={c.change} />
                          </td>
                          <td className="py-2 pr-3 tabular-nums">
                            {formatScorePct(c.baseline_score)} ({c.baseline_status})
                          </td>
                          <td className="py-2 pr-3 tabular-nums">
                            {formatScorePct(c.candidate_score)} ({c.candidate_status})
                          </td>
                          <td className="py-2 pr-3 tabular-nums">
                            {formatPassRateDelta(c.score_delta)}
                          </td>
                          <td className="py-2 tabular-nums">
                            {formatSignedDelta(c.latency_delta_ms, " ms")}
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
      ) : null}
    </div>
  );
}
