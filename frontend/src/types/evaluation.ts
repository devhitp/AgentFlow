export type DatasetTargetType = "agent" | "workflow" | "both";
export type EvalRunStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "failed"
  | "partial"
  | "cancelled";
export type EvalCaseResultStatus =
  | "pending"
  | "running"
  | "passed"
  | "failed"
  | "error"
  | "interrupted_approval"
  | "cancelled";

export interface EvaluatorMeta {
  evaluator_type: string;
  version: string;
  description: string;
  deterministic: boolean;
  requires_judge: boolean;
  config_schema: Record<string, unknown>;
}

export interface EvaluatorConfig {
  evaluator_type: string;
  name?: string | null;
  weight?: number;
  enabled?: boolean;
  required?: boolean;
  config?: Record<string, unknown>;
}

export interface SuiteThresholds {
  min_case_score: number;
  min_pass_rate: number;
  max_regression_drop: number;
  on_judge_error: "error" | "skip";
}

export interface EvaluationDataset {
  id: string;
  owner_id: string;
  name: string;
  description: string | null;
  target_type: DatasetTargetType;
  version: number;
  tags_json: string[] | null;
  case_count?: number;
  created_at: string;
  updated_at: string;
}

export interface EvaluationCase {
  id: string;
  dataset_id: string;
  owner_id: string;
  case_key: string;
  category: string | null;
  input_message: string;
  expected_output: string | null;
  expected_tools_json: string[] | null;
  expected_tool_args_json: Record<string, unknown> | null;
  expected_workflow_status: string | null;
  reference_context: string | null;
  metadata_json: Record<string, unknown> | null;
  is_active: boolean;
  sequence_number: number;
  created_at: string;
  updated_at: string;
}

export interface EvaluationSuite {
  id: string;
  owner_id: string;
  name: string;
  description: string | null;
  version: number;
  evaluators_json: EvaluatorConfig[];
  thresholds_json: SuiteThresholds | null;
  judge_provider: string | null;
  judge_model: string | null;
  judge_temperature: number | null;
  judge_max_tokens: number | null;
  created_at: string;
  updated_at: string;
}

export interface EvaluationSummaryMetrics {
  total_cases: number;
  completed_cases: number;
  passed_cases: number;
  failed_cases: number;
  error_cases: number;
  skipped_cases: number;
  cancelled_cases: number;
  interrupted_approval_cases: number;
  pass_rate: number;
  decided_pass_rate?: number;
  error_rate: number;
  avg_overall_score: number;
  latency_ms: { avg: number; min: number; max: number; p50: number; p95: number };
  tokens: { total_prompt: number; total_completion: number; avg_per_case: number };
  by_evaluator: Record<string, { counts: Record<string, number>; avg_score: number | null }>;
  by_category: Record<
    string,
    { total: number; passed: number; pass_rate: number; avg_score: number | null }
  >;
  judge: {
    evaluated_count: number;
    error_count: number;
    avg_score: number | null;
    total_prompt_tokens: number;
    total_completion_tokens: number;
    total_duration_ms: number;
  };
}

export interface EvaluationRun {
  id: string;
  owner_id: string;
  dataset_id: string | null;
  suite_id: string | null;
  target_type: "agent" | "workflow";
  target_id: string;
  label: string | null;
  config_hash: string;
  data_hash: string;
  config_snapshot_json: Record<string, unknown>;
  data_snapshot_json: Record<string, unknown>;
  snapshot_meta_json: {
    schema_version?: string;
    config_hash?: string;
    data_hash?: string;
    combined_hash?: string;
    reproducibility_level?: string;
    mutable_dependencies?: string[];
    limitations?: string[];
    captured_at?: string;
  };
  status: EvalRunStatus;
  total_cases: number;
  completed_cases: number;
  passed_cases: number;
  failed_cases: number;
  error_cases: number;
  summary_metrics_json: EvaluationSummaryMetrics | null;
  error_code: string | null;
  error_message: string | null;
  cancel_requested_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface EvaluatorResultEntry {
  evaluator_type: string;
  evaluator_name: string;
  evaluator_version: string;
  status: "passed" | "failed" | "error" | "skipped";
  score: number | null;
  passed: boolean | null;
  reason: string;
  evidence: Record<string, unknown>;
  error_code: string | null;
  error_message: string | null;
  duration_ms: number;
  weight?: number;
  required?: boolean;
}

export interface JudgeResultEntry {
  judge_version?: string;
  status: string;
  score: number | null;
  passed: boolean | null;
  reasoning: string | null;
  evidence: string[];
  provider: string | null;
  model_name: string | null;
  attempts: number;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  duration_ms?: number;
  error_code?: string | null;
  error_message?: string | null;
  self_judged?: boolean;
}

export interface EvaluationCaseResult {
  id: string;
  run_id: string;
  case_id: string | null;
  owner_id: string;
  case_key: string;
  category: string | null;
  status: EvalCaseResultStatus;
  input_message: string;
  expected_snapshot_json: Record<string, unknown> | null;
  actual_output: string | null;
  actual_model_name: string | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  duration_ms: number | null;
  tool_calls_json: Record<string, unknown>[] | null;
  retrieval_metadata_json: Record<string, unknown> | null;
  evaluator_results_json: EvaluatorResultEntry[] | null;
  judge_results_json: JudgeResultEntry | null;
  overall_score: number | null;
  passed: boolean | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface EvaluationJob {
  id: string;
  run_id: string;
  owner_id: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  worker_id: string | null;
  lease_expires_at: string | null;
  heartbeat_at: string | null;
  last_error_code: string | null;
  last_error_message: string | null;
}

export interface RunComparisonCaseDiff {
  case_key: string;
  category: string | null;
  change: "regressed" | "improved" | "unchanged" | "error_changed" | "error_unchanged";
  baseline_status: string;
  candidate_status: string;
  baseline_score: number | null;
  candidate_score: number | null;
  score_delta: number | null;
  latency_delta_ms: number | null;
  token_delta: number | null;
  evaluator_deltas: Record<string, number | null>;
}

export interface RunComparisonResponse {
  verdict: "improved" | "neutral" | "regressed" | "incompatible";
  compatible: boolean;
  compatibility: {
    same_target_type: boolean;
    same_dataset_snapshot: boolean;
    same_suite_config: boolean;
  };
  warnings: string[];
  baseline_run_id: string;
  candidate_run_id: string;
  baseline_config_hash: string;
  candidate_config_hash: string;
  shared_cases: number;
  baseline_only_cases: string[];
  candidate_only_cases: string[];
  counts: {
    regressed: number;
    improved: number;
    unchanged: number;
    error_changed: number;
    error_unchanged?: number;
  };
  deltas: {
    pass_rate: number;
    avg_overall_score: number;
    p50_latency_ms: number;
    p95_latency_ms: number;
    avg_tokens_per_case: number;
  };
  cases: RunComparisonCaseDiff[];
}
