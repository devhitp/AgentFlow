export type EvalStatusTone = "ok" | "warn" | "error" | "muted" | "info";

export function isTerminalEvalRunStatus(status: string): boolean {
  return (
    status === "succeeded" ||
    status === "failed" ||
    status === "partial" ||
    status === "cancelled"
  );
}

export function classifyEvalStatusTone(status: string): EvalStatusTone {
  if (status === "succeeded" || status === "passed" || status === "improved") return "ok";
  if (status === "failed" || status === "error" || status === "regressed") return "error";
  if (
    status === "partial" ||
    status === "incompatible" ||
    status === "error_changed" ||
    status === "error_unchanged" ||
    status === "interrupted_approval"
  ) {
    return "warn";
  }
  if (status === "queued" || status === "running") return "info";
  return "muted";
}

export function formatScorePct(score: number | null | undefined): string {
  if (score === null || score === undefined || !Number.isFinite(score)) return "—";
  return `${Math.round(score * 100)}%`;
}

export function formatSignedDelta(delta: number | null | undefined, suffix = ""): string {
  if (delta === null || delta === undefined || !Number.isFinite(delta)) return "—";
  const sign = delta > 0 ? "+" : "";
  return `${sign}${delta}${suffix}`;
}

export function formatPassRateDelta(delta: number | null | undefined): string {
  if (delta === null || delta === undefined || !Number.isFinite(delta)) return "—";
  const pct = Math.round(delta * 1000) / 10;
  const sign = pct > 0 ? "+" : "";
  return `${sign}${pct}%`;
}

export function shortHash(hash: string | null | undefined): string {
  if (!hash) return "—";
  return hash.slice(0, 12);
}
