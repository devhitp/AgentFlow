export interface DependencyStatus {
  status: "ok" | "degraded" | "unavailable" | "not_configured";
  latency_ms: number | null;
  detail: string | null;
}

export interface ReadinessResponse {
  status: "ready" | "not_ready";
  service: string;
  version: string;
  timestamp: string;
  checks: Record<string, DependencyStatus>;
}

export interface ExecutionAnalytics {
  total_executions: number;
  by_status: Record<string, number>;
  success_rate: number;
  failure_rate: number;
  cancellation_rate: number;
  avg_execution_duration_ms: number;
  avg_step_duration_ms: number;
  avg_approval_wait_ms: number;
}

export interface QueueSummary {
  queued_jobs: number;
  claimed_jobs: number;
  running_jobs: number;
  completed_jobs: number;
  failed_jobs: number;
  cancelled_jobs: number;
  expired_leases: number;
  retried_jobs: number;
  avg_queue_wait_ms: number;
}

export interface WorkerRecord {
  worker_id: string;
  status: "starting" | "idle" | "busy" | "draining" | "stopped" | "stale";
  reported_status: string;
  is_stale: boolean;
  concurrency: number;
  current_job_id: string | null;
  current_execution_id: string | null;
  processed_jobs: number;
  failed_jobs: number;
  started_at: string;
  last_heartbeat_at: string;
  stopped_at: string | null;
}

export interface ExecutionEvent {
  id: string;
  execution_id: string;
  workflow_id: string;
  job_id: string | null;
  event_type: string;
  correlation_id: string | null;
  metadata_json: Record<string, unknown> | null;
  created_at: string;
}

export interface RecentFailure {
  execution_id: string;
  workflow_id: string;
  error_code: string | null;
  error_message: string | null;
  attempt_count: number;
  max_attempts: number;
  completed_at: string | null;
}

export interface OperationsOverview {
  scope: "owner" | "admin";
  is_admin: boolean;
  executions: ExecutionAnalytics;
  queue: QueueSummary;
  recent_failures: RecentFailure[];
  recent_events: ExecutionEvent[];
  global_queue?: QueueSummary;
  workers?: WorkerRecord[];
}
