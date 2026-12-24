"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Activity,
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Cpu,
  Database,
  Loader2,
  RefreshCw,
  Server,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDateTime, formatDurationMs } from "@/components/workflows/workflow-status-badge";
import { ApiClientError, operationsApi } from "@/lib/api-client";
import {
  classifyDependencyTone,
  classifyWorkerTone,
  formatEventLabel,
  type HealthTone,
} from "@/lib/operations";
import type { OperationsOverview, ReadinessResponse } from "@/types/operations";

const POLL_INTERVAL_MS = 10000;

function ToneBadge({ tone, label }: { tone: HealthTone; label: string }) {
  if (tone === "ok") {
    return (
      <Badge variant="accent" className="text-[10px]">
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        {label}
      </Badge>
    );
  }
  if (tone === "warn") {
    return (
      <Badge
        variant="outline"
        className="border-amber-500/40 bg-amber-500/10 text-[10px] text-amber-700 dark:text-amber-300"
      >
        <AlertCircle className="h-3 w-3" aria-hidden="true" />
        {label}
      </Badge>
    );
  }
  if (tone === "error") {
    return (
      <Badge
        variant="outline"
        className="border-red-500/40 bg-red-500/10 text-[10px] text-red-700 dark:text-red-300"
      >
        <AlertCircle className="h-3 w-3" aria-hidden="true" />
        {label}
      </Badge>
    );
  }
  return (
    <Badge variant="outline" className="text-[10px] text-muted-foreground">
      {label}
    </Badge>
  );
}

async function fetchReadinessPayload(): Promise<ReadinessResponse | null> {
  try {
    const response = await fetch("/api/ready", { credentials: "same-origin", cache: "no-store" });
    if (!response.headers.get("content-type")?.includes("application/json")) return null;
    return (await response.json()) as ReadinessResponse;
  } catch {
    return null;
  }
}

export function OperationsDashboardClient() {
  const router = useRouter();
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const [overview, setOverview] = useState<OperationsOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadData = useCallback(
    async (isBackground = false) => {
      if (isBackground) setRefreshing(true);
      else setLoading(true);
      try {
        const [readyRes, ovRes] = await Promise.all([
          fetchReadinessPayload(),
          operationsApi.overview(),
        ]);
        setReadiness(readyRes);
        setOverview(ovRes);
        setErrorMessage(null);
      } catch (error) {
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setErrorMessage(
          error instanceof ApiClientError ? error.message : "Failed to load operational metrics."
        );
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [router]
  );

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const run = async (background: boolean) => {
      if (!active) return;
      await loadData(background);
      if (active) {
        timer = setTimeout(() => void run(true), POLL_INTERVAL_MS);
      }
    };

    void run(false);

    return () => {
      active = false;
      if (timer) clearTimeout(timer);
    };
  }, [loadData]);

  if (loading && !overview) {
    return (
      <div className="space-y-4" aria-busy="true">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, idx) => (
            <Card key={idx}>
              <CardHeader className="space-y-2">
                <div className="h-3 w-24 animate-pulse rounded bg-muted" />
                <div className="h-6 w-16 animate-pulse rounded bg-muted" />
              </CardHeader>
            </Card>
          ))}
        </div>
        <div className="h-48 w-full animate-pulse rounded-lg bg-muted" />
      </div>
    );
  }

  const checks = readiness?.checks ?? {};
  const queue = overview?.is_admin && overview.global_queue ? overview.global_queue : overview?.queue;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
              Operations
            </h1>
            {overview ? (
              <Badge variant={overview.is_admin ? "accent" : "outline"} className="text-[10px]">
                {overview.is_admin ? "Admin scope" : "Account scope"}
              </Badge>
            ) : null}
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            Dependency readiness, queue pressure, execution analytics, and lifecycle trace events.
          </p>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => void loadData(true)}
          disabled={refreshing}
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} aria-hidden="true" />
          Refresh
        </Button>
      </div>

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-700 dark:text-red-300"
        >
          {errorMessage}
        </div>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-1.5 text-xs">
              <Server className="h-3.5 w-3.5" aria-hidden="true" />
              API Readiness
            </CardDescription>
          </CardHeader>
          <CardContent className="flex items-center justify-between gap-2">
            <ToneBadge
              tone={
                readiness?.status === "ready"
                  ? "ok"
                  : readiness?.status === "not_ready"
                    ? "error"
                    : "muted"
              }
              label={readiness?.status ?? "unknown"}
            />
            <span className="font-mono text-[10px] text-muted-foreground">
              {readiness?.version ? `v${readiness.version}` : "—"}
            </span>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-1.5 text-xs">
              <Database className="h-3.5 w-3.5" aria-hidden="true" />
              Database &amp; pgvector
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <ToneBadge
                tone={classifyDependencyTone(checks.database)}
                label={checks.database?.status ?? "unknown"}
              />
              <span className="font-mono text-[10px] text-muted-foreground">
                {checks.database?.latency_ms !== null && checks.database?.latency_ms !== undefined
                  ? `${checks.database.latency_ms}ms`
                  : "—"}
              </span>
            </div>
            <p className="font-mono text-[10px] text-muted-foreground">
              pgvector: {checks.pgvector?.status ?? "unknown"}
              {checks.pgvector?.detail ? ` (${checks.pgvector.detail})` : ""}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-1.5 text-xs">
              <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
              Workers
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-1">
            <ToneBadge
              tone={classifyDependencyTone(checks.workers)}
              label={checks.workers?.status ?? "unknown"}
            />
            <p className="font-mono text-[10px] text-muted-foreground">
              {checks.workers?.detail ?? "—"}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center gap-1.5 text-xs">
              <Activity className="h-3.5 w-3.5" aria-hidden="true" />
              Ollama Provider
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-1">
            <ToneBadge
              tone={classifyDependencyTone(checks.ollama)}
              label={checks.ollama?.status ?? "unknown"}
            />
            <p className="font-mono text-[10px] text-muted-foreground">
              {checks.ollama?.detail ?? "—"}
            </p>
          </CardContent>
        </Card>
      </div>

      {overview ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">Execution Analytics</CardTitle>
              <CardDescription>Scoped to your authenticated account.</CardDescription>
            </CardHeader>
            <CardContent className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Total runs</p>
                <p className="mt-1 font-mono text-lg font-semibold text-foreground">
                  {overview.executions.total_executions}
                </p>
              </div>
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Success rate</p>
                <p className="mt-1 font-mono text-lg font-semibold text-emerald-600 dark:text-emerald-400">
                  {overview.executions.success_rate}%
                </p>
              </div>
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Failure rate</p>
                <p className="mt-1 font-mono text-lg font-semibold text-red-600 dark:text-red-400">
                  {overview.executions.failure_rate}%
                </p>
              </div>
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Avg run duration</p>
                <p className="mt-1 font-mono text-sm font-medium text-foreground">
                  {formatDurationMs(overview.executions.avg_execution_duration_ms)}
                </p>
              </div>
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Avg step duration</p>
                <p className="mt-1 font-mono text-sm font-medium text-foreground">
                  {formatDurationMs(overview.executions.avg_step_duration_ms)}
                </p>
              </div>
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Avg approval wait</p>
                <p className="mt-1 font-mono text-sm font-medium text-foreground">
                  {formatDurationMs(overview.executions.avg_approval_wait_ms)}
                </p>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-sm">
                {overview.is_admin ? "Global Queue Status" : "My Queue Status"}
              </CardTitle>
              <CardDescription>Durable job queue counts and recovery pressure.</CardDescription>
            </CardHeader>
            <CardContent className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Queued</p>
                <p className="mt-1 font-mono text-lg font-semibold text-foreground">
                  {queue?.queued_jobs ?? 0}
                </p>
              </div>
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Running</p>
                <p className="mt-1 font-mono text-lg font-semibold text-foreground">
                  {(queue?.claimed_jobs ?? 0) + (queue?.running_jobs ?? 0)}
                </p>
              </div>
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Failed</p>
                <p className="mt-1 font-mono text-lg font-semibold text-red-600 dark:text-red-400">
                  {queue?.failed_jobs ?? 0}
                </p>
              </div>
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Expired leases</p>
                <p className="mt-1 font-mono text-sm font-medium text-foreground">
                  {queue?.expired_leases ?? 0}
                </p>
              </div>
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Retried jobs</p>
                <p className="mt-1 font-mono text-sm font-medium text-foreground">
                  {queue?.retried_jobs ?? 0}
                </p>
              </div>
              <div className="rounded-md border border-border bg-muted/20 p-3">
                <p className="text-[10px] text-muted-foreground">Avg queue wait</p>
                <p className="mt-1 font-mono text-sm font-medium text-foreground">
                  {formatDurationMs(queue?.avg_queue_wait_ms ?? 0)}
                </p>
              </div>
            </CardContent>
          </Card>
        </div>
      ) : null}

      {overview?.is_admin ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Registered Workers</CardTitle>
            <CardDescription>
              Admin-only heartbeat registry showing live, stale, and stopped worker processes.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!overview.workers || overview.workers.length === 0 ? (
              <p className="rounded-md border border-dashed border-border bg-muted/20 py-8 text-center text-xs text-muted-foreground">
                No workers have registered yet. Start one with{" "}
                <code className="font-mono text-foreground">python -m app.worker</code>.
              </p>
            ) : (
              <div className="overflow-x-auto rounded-md border border-border">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/40 text-[10px] uppercase tracking-wide text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2 font-medium">Worker ID</th>
                      <th className="px-3 py-2 font-medium">Status</th>
                      <th className="px-3 py-2 font-medium">Processed</th>
                      <th className="px-3 py-2 font-medium">Failed</th>
                      <th className="px-3 py-2 font-medium">Current Job</th>
                      <th className="px-3 py-2 font-medium">Last Heartbeat</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {overview.workers.map((worker) => (
                      <tr key={worker.worker_id}>
                        <td className="px-3 py-2.5 font-mono text-[11px] text-foreground">
                          {worker.worker_id}
                        </td>
                        <td className="px-3 py-2.5">
                          <ToneBadge tone={classifyWorkerTone(worker)} label={worker.status} />
                        </td>
                        <td className="px-3 py-2.5 font-mono text-[11px]">
                          {worker.processed_jobs}
                        </td>
                        <td className="px-3 py-2.5 font-mono text-[11px]">{worker.failed_jobs}</td>
                        <td className="px-3 py-2.5 font-mono text-[10px] text-muted-foreground">
                          {worker.current_job_id ? `${worker.current_job_id.slice(0, 8)}…` : "—"}
                        </td>
                        <td className="px-3 py-2.5 text-[11px] text-muted-foreground">
                          {formatDateTime(worker.last_heartbeat_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Recent Lifecycle Events</CardTitle>
            <CardDescription>Sanitized trace events scoped to your executions.</CardDescription>
          </CardHeader>
          <CardContent>
            {!overview || overview.recent_events.length === 0 ? (
              <p className="rounded-md border border-dashed border-border bg-muted/20 py-8 text-center text-xs text-muted-foreground">
                No execution events recorded yet.
              </p>
            ) : (
              <ul className="divide-y divide-border rounded-md border border-border">
                {overview.recent_events.map((ev) => (
                  <li
                    key={ev.id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 text-xs"
                  >
                    <div className="min-w-0 space-y-0.5">
                      <p className="font-medium capitalize text-foreground">
                        {formatEventLabel(ev.event_type)}
                      </p>
                      <p className="font-mono text-[10px] text-muted-foreground">
                        exec {ev.execution_id.slice(0, 8)}…
                        {ev.correlation_id ? ` · req ${ev.correlation_id.slice(0, 8)}…` : ""}
                      </p>
                    </div>
                    <span className="text-[10px] text-muted-foreground">
                      {formatDateTime(ev.created_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Recent Failures</CardTitle>
            <CardDescription>Failed executions with sanitized error summaries.</CardDescription>
          </CardHeader>
          <CardContent>
            {!overview || overview.recent_failures.length === 0 ? (
              <p className="rounded-md border border-dashed border-border bg-muted/20 py-8 text-center text-xs text-muted-foreground">
                No recent failed executions.
              </p>
            ) : (
              <ul className="divide-y divide-border rounded-md border border-border">
                {overview.recent_failures.map((fail) => (
                  <li
                    key={fail.execution_id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 text-xs"
                  >
                    <div className="min-w-0 space-y-0.5">
                      <p className="font-mono text-[11px] font-medium text-red-600 dark:text-red-400">
                        {fail.error_code ?? "execution_failed"}
                      </p>
                      <p className="truncate text-[11px] text-muted-foreground">
                        {fail.error_message ?? "Execution failed"} · attempts {fail.attempt_count}/
                        {fail.max_attempts}
                      </p>
                    </div>
                    <Link
                      href={`/workflows/${fail.workflow_id}/executions/${fail.execution_id}`}
                      className="inline-flex shrink-0 items-center gap-1 text-[11px] font-medium text-foreground hover:underline"
                    >
                      Inspect
                      <ArrowRight className="h-3 w-3" aria-hidden="true" />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      {refreshing ? (
        <div className="flex items-center justify-end gap-1.5 text-[10px] text-muted-foreground">
          <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
          Syncing metrics…
        </div>
      ) : null}
    </div>
  );
}
