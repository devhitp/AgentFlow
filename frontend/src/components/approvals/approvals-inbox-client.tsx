"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  Loader2,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import {
  formatDateTime,
  WorkflowStatusBadge,
} from "@/components/workflows/workflow-status-badge";
import { ApiClientError, approvalsApi } from "@/lib/api-client";
import type { ApprovalRequest, ApprovalStatus } from "@/types/workflow";

const STATUS_TABS: { value: ApprovalStatus | "all"; label: string }[] = [
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "expired", label: "Expired" },
  { value: "cancelled", label: "Cancelled" },
  { value: "all", label: "All" },
];

export function ApprovalsInboxClient() {
  const router = useRouter();
  const [filter, setFilter] = useState<ApprovalStatus | "all">("pending");
  const [items, setItems] = useState<ApprovalRequest[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [decisionTarget, setDecisionTarget] = useState<{
    approval: ApprovalRequest;
    action: "approve" | "reject";
  } | null>(null);
  const [comment, setComment] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadApprovals = useCallback(
    async (activeFilter: ApprovalStatus | "all") => {
      setLoading(true);
      setErrorMessage(null);
      try {
        const res = await approvalsApi.list({
          status: activeFilter === "all" ? undefined : activeFilter,
          limit: 50,
          offset: 0,
        });
        setItems(res.items);
        setTotal(res.total);
      } catch (error) {
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setErrorMessage(
          error instanceof ApiClientError ? error.message : "Failed to load approval requests."
        );
      } finally {
        setLoading(false);
      }
    },
    [router]
  );

  useEffect(() => {
    let active = true;
    approvalsApi
      .list({ status: filter === "all" ? undefined : filter, limit: 50, offset: 0 })
      .then((res) => {
        if (!active) return;
        setItems(res.items);
        setTotal(res.total);
        setErrorMessage(null);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setErrorMessage(
          error instanceof ApiClientError ? error.message : "Failed to load approval requests."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [filter, router]);

  async function handleConfirmDecision() {
    if (!decisionTarget) return;
    setSubmitting(true);
    setErrorMessage(null);
    setNotice(null);
    try {
      const trimmed = comment.trim() || undefined;
      if (decisionTarget.action === "approve") {
        await approvalsApi.approve(decisionTarget.approval.id, trimmed);
        setNotice(
          `Approved "${decisionTarget.approval.display_name}". Resume job enqueued for worker execution.`
        );
      } else {
        await approvalsApi.reject(decisionTarget.approval.id, trimmed);
        setNotice(
          `Rejected "${decisionTarget.approval.display_name}". Workflow execution terminated.`
        );
      }
      setDecisionTarget(null);
      setComment("");
      await loadApprovals(filter);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to submit approval decision."
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
            Approvals
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Review paused human-in-the-loop workflow checkpoints. Decisions resume or terminate the
            underlying LangGraph execution securely.
          </p>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => void loadApprovals(filter)}
          disabled={loading}
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
          Refresh
        </Button>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {STATUS_TABS.map((tab) => (
          <button
            key={tab.value}
            type="button"
            onClick={() => setFilter(tab.value)}
            className={`rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
              filter === tab.value
                ? "border-foreground bg-foreground text-background"
                : "border-border bg-card text-muted-foreground hover:text-foreground"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {notice ? (
        <div
          role="status"
          className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-700 dark:text-emerald-300"
        >
          {notice}
        </div>
      ) : null}

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-700 dark:text-red-300"
        >
          {errorMessage}
        </div>
      ) : null}

      {loading ? (
        <div className="space-y-3" aria-busy="true">
          {Array.from({ length: 2 }).map((_, idx) => (
            <Card key={idx}>
              <CardHeader className="space-y-2">
                <div className="h-4 w-48 animate-pulse rounded bg-muted" />
                <div className="h-3 w-72 animate-pulse rounded bg-muted" />
              </CardHeader>
              <CardContent>
                <div className="h-16 w-full animate-pulse rounded bg-muted" />
              </CardContent>
            </Card>
          ))}
        </div>
      ) : items.length === 0 ? (
        <Card className="border-dashed">
          <CardContent className="flex flex-col items-center justify-center py-14 text-center">
            <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-md border border-border bg-muted/40 text-muted-foreground">
              <ShieldCheck className="h-5 w-5" aria-hidden="true" />
            </div>
            <p className="text-sm font-medium text-foreground">
              No {filter === "all" ? "" : `${filter} `}approvals
            </p>
            <p className="mt-1 max-w-sm text-xs text-muted-foreground">
              When a workflow reaches an Approval node, it checkpoints its state, releases the
              worker, and appears here for your review.
            </p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-4">
          {items.map((item) => {
            const contextText = String(item.context_json?.context ?? "");
            return (
              <Card key={item.id}>
                <CardHeader className="flex flex-col gap-2 pb-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <CardTitle className="text-sm font-semibold">{item.display_name}</CardTitle>
                      <WorkflowStatusBadge status={item.status} />
                      <Badge variant="neutral" className="font-mono text-[10px]">
                        {item.node_key}
                      </Badge>
                    </div>
                    <CardDescription className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                      <span>Workflow: {item.workflow_name ?? item.workflow_id.slice(0, 8)}</span>
                      <Link
                        href={`/workflows/${item.workflow_id}/executions/${item.workflow_execution_id}`}
                        className="font-mono text-[11px] underline hover:text-foreground"
                      >
                        exec {item.workflow_execution_id.slice(0, 8)}…
                      </Link>
                      <span>Requested {formatDateTime(item.created_at)}</span>
                      {item.expires_at ? (
                        <span>Expires {formatDateTime(item.expires_at)}</span>
                      ) : null}
                    </CardDescription>
                  </div>

                  {item.status === "pending" ? (
                    <div className="flex shrink-0 items-center gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="border-red-500/30 text-red-600 hover:bg-red-500/10 dark:text-red-400"
                        onClick={() => {
                          setComment("");
                          setDecisionTarget({ approval: item, action: "reject" });
                        }}
                      >
                        <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                        Reject
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        onClick={() => {
                          setComment("");
                          setDecisionTarget({ approval: item, action: "approve" });
                        }}
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        Approve
                      </Button>
                    </div>
                  ) : null}
                </CardHeader>

                <CardContent className="space-y-3 text-xs">
                  <div>
                    <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                      Instructions
                    </p>
                    <p className="mt-1 text-foreground">{item.instructions}</p>
                  </div>

                  {contextText ? (
                    <div>
                      <p className="text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
                        Review Context
                      </p>
                      <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap rounded-md border border-border bg-muted/25 p-3 font-mono text-[11px] text-foreground">
                        {contextText}
                      </pre>
                    </div>
                  ) : null}

                  {item.decision_comment ? (
                    <div className="border-t border-border pt-2 text-[11px] text-muted-foreground">
                      <strong className="text-foreground">Decision comment:</strong>{" "}
                      {item.decision_comment}
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            );
          })}
          <p className="text-xs text-muted-foreground">
            {total} {total === 1 ? "request" : "requests"} total
          </p>
        </div>
      )}

      <Dialog
        open={Boolean(decisionTarget)}
        onOpenChange={(open) => {
          if (!open && !submitting) setDecisionTarget(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              {decisionTarget?.action === "approve"
                ? "Confirm approval"
                : "Confirm rejection"}
            </DialogTitle>
            <DialogDescription>
              {decisionTarget?.action === "approve"
                ? "This will mark the approval as granted and enqueue a resume job from the saved LangGraph checkpoint."
                : "This action is irreversible and will terminate the paused workflow execution."}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2">
            <Textarea
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              placeholder="Optional reviewer comment…"
              rows={3}
              disabled={submitting}
            />
          </div>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setDecisionTarget(null)}
              disabled={submitting}
            >
              Cancel
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={submitting}
              onClick={() => void handleConfirmDecision()}
              className={
                decisionTarget?.action === "reject"
                  ? "bg-red-600 text-white hover:bg-red-700"
                  : undefined
              }
            >
              {submitting ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                  Submitting…
                </>
              ) : decisionTarget?.action === "approve" ? (
                "Confirm approve"
              ) : (
                "Confirm reject"
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
