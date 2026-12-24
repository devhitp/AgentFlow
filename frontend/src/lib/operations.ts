import type { DependencyStatus, WorkerRecord } from "@/types/operations";

export type HealthTone = "ok" | "warn" | "error" | "muted";

export function classifyDependencyTone(dep: DependencyStatus | undefined): HealthTone {
  if (!dep) return "muted";
  if (dep.status === "ok") return "ok";
  if (dep.status === "degraded") return "warn";
  if (dep.status === "unavailable") return "error";
  return "muted";
}

export function classifyWorkerTone(worker: WorkerRecord): HealthTone {
  if (worker.is_stale || worker.status === "stale") return "error";
  if (worker.status === "busy" || worker.status === "idle" || worker.status === "starting") {
    return "ok";
  }
  if (worker.status === "draining") return "warn";
  return "muted";
}

export function formatEventLabel(eventType: string): string {
  return eventType.replaceAll("_", " ");
}
