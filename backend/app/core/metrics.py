"""Lightweight bounded-cardinality operational metrics registry."""

from __future__ import annotations

import threading
from collections import defaultdict
from dataclasses import dataclass
from typing import Any


def _status_class(status_code: int) -> str:
    return f"{status_code // 100}xx"


@dataclass(slots=True)
class _LatencyStats:
    count: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0

    def observe(self, duration_ms: float) -> None:
        self.count += 1
        self.total_ms += max(0.0, duration_ms)
        if duration_ms > self.max_ms:
            self.max_ms = duration_ms

    def avg_ms(self) -> float:
        return round(self.total_ms / self.count, 2) if self.count > 0 else 0.0


class MetricsRegistry:
    """Thread-safe in-memory metrics using strictly bounded labels (no IDs as labels)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._api_requests: dict[tuple[str, str], int] = defaultdict(int)
        self._api_errors = 0
        self._api_latency = _LatencyStats()

        self._provider_requests: dict[str, int] = defaultdict(int)
        self._provider_errors: dict[str, int] = defaultdict(int)
        self._provider_timeouts: dict[str, int] = defaultdict(int)
        self._provider_latency: dict[str, _LatencyStats] = defaultdict(_LatencyStats)

        self._queue_retries = 0
        self._queue_lease_recoveries = 0

        self._eval_runs: dict[str, int] = defaultdict(int)
        self._eval_cases: dict[str, int] = defaultdict(int)
        self._eval_judge_errors = 0
        self._eval_run_latency = _LatencyStats()

    def observe_api_request(self, *, method: str, status_code: int, duration_ms: float) -> None:
        bounded_method = method.upper() if method else "UNKNOWN"
        status_bucket = _status_class(status_code)
        with self._lock:
            self._api_requests[(bounded_method, status_bucket)] += 1
            if status_code >= 400:
                self._api_errors += 1
            self._api_latency.observe(duration_ms)

    def observe_provider_call(
        self,
        *,
        provider: str,
        duration_ms: float,
        failed: bool = False,
        timed_out: bool = False,
    ) -> None:
        key = provider.lower()[:32]
        with self._lock:
            self._provider_requests[key] += 1
            self._provider_latency[key].observe(duration_ms)
            if failed:
                self._provider_errors[key] += 1
            if timed_out:
                self._provider_timeouts[key] += 1

    def inc_queue_retry(self, count: int = 1) -> None:
        with self._lock:
            self._queue_retries += count

    def inc_lease_recovery(self, count: int = 1) -> None:
        with self._lock:
            self._queue_lease_recoveries += count

    def observe_eval_run(self, *, status: str, duration_ms: float) -> None:
        bounded = status.lower()[:24]
        with self._lock:
            self._eval_runs[bounded] += 1
            self._eval_run_latency.observe(duration_ms)

    def observe_eval_case(self, *, status: str) -> None:
        bounded = status.lower()[:24]
        with self._lock:
            self._eval_cases[bounded] += 1

    def inc_eval_judge_error(self, count: int = 1) -> None:
        with self._lock:
            self._eval_judge_errors += count

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            status_dist: dict[str, int] = defaultdict(int)
            total_requests = 0
            for (_method, status_bucket), count in self._api_requests.items():
                status_dist[status_bucket] += count
                total_requests += count

            providers: dict[str, Any] = {}
            for name, count in self._provider_requests.items():
                providers[name] = {
                    "request_count": count,
                    "error_count": self._provider_errors[name],
                    "timeout_count": self._provider_timeouts[name],
                    "avg_latency_ms": self._provider_latency[name].avg_ms(),
                }

            return {
                "metrics_scope": "process_local",
                "api": {
                    "request_count": total_requests,
                    "error_count": self._api_errors,
                    "avg_latency_ms": self._api_latency.avg_ms(),
                    "max_latency_ms": round(self._api_latency.max_ms, 2),
                    "status_distribution": dict(status_dist),
                },
                "providers": providers,
                "queue_counters": {
                    "retries_scheduled": self._queue_retries,
                    "leases_recovered": self._queue_lease_recoveries,
                },
                "evaluations": {
                    "runs_by_status": dict(self._eval_runs),
                    "cases_by_status": dict(self._eval_cases),
                    "judge_errors": self._eval_judge_errors,
                    "avg_run_duration_ms": self._eval_run_latency.avg_ms(),
                },
            }

    def render_prometheus(self) -> str:
        """Render bounded-cardinality Prometheus exposition format metrics."""
        lines: list[str] = [
            "# HELP agentflow_api_requests_total Total HTTP requests by method and status class.",
            "# TYPE agentflow_api_requests_total counter",
        ]
        with self._lock:
            for (method, status_bucket), count in sorted(self._api_requests.items()):
                lines.append(
                    f'agentflow_api_requests_total{{method="{method}",status="{status_bucket}"}} '
                    f"{count}"
                )
            lines.extend(
                [
                    "# HELP agentflow_api_errors_total Total HTTP 4xx/5xx responses.",
                    "# TYPE agentflow_api_errors_total counter",
                    f"agentflow_api_errors_total {self._api_errors}",
                    "# HELP agentflow_api_latency_ms_avg Average HTTP request latency (ms).",
                    "# TYPE agentflow_api_latency_ms_avg gauge",
                    f"agentflow_api_latency_ms_avg {self._api_latency.avg_ms()}",
                    "# HELP agentflow_queue_retries_total Total retries scheduled by this process.",
                    "# TYPE agentflow_queue_retries_total counter",
                    f"agentflow_queue_retries_total {self._queue_retries}",
                    "# HELP agentflow_queue_lease_recoveries_total Expired leases recovered.",
                    "# TYPE agentflow_queue_lease_recoveries_total counter",
                    f"agentflow_queue_lease_recoveries_total {self._queue_lease_recoveries}",
                ]
            )
            for name in sorted(self._provider_requests.keys()):
                lines.append(
                    f'agentflow_provider_requests_total{{provider="{name}"}} '
                    f"{self._provider_requests[name]}"
                )
                lines.append(
                    f'agentflow_provider_errors_total{{provider="{name}"}} '
                    f"{self._provider_errors[name]}"
                )
                lines.append(
                    f'agentflow_provider_timeouts_total{{provider="{name}"}} '
                    f"{self._provider_timeouts[name]}"
                )
                lines.append(
                    f'agentflow_provider_latency_ms_avg{{provider="{name}"}} '
                    f"{self._provider_latency[name].avg_ms()}"
                )
            lines.extend(
                [
                    "# HELP agentflow_eval_judge_errors_total Total LLM judge errors.",
                    "# TYPE agentflow_eval_judge_errors_total counter",
                    f"agentflow_eval_judge_errors_total {self._eval_judge_errors}",
                    "# HELP agentflow_eval_run_duration_ms_avg Average evaluation run duration.",
                    "# TYPE agentflow_eval_run_duration_ms_avg gauge",
                    f"agentflow_eval_run_duration_ms_avg {self._eval_run_latency.avg_ms()}",
                ]
            )
            for st in sorted(self._eval_runs):
                lines.append(f'agentflow_eval_runs_total{{status="{st}"}} {self._eval_runs[st]}')
            for st in sorted(self._eval_cases):
                lines.append(f'agentflow_eval_cases_total{{status="{st}"}} {self._eval_cases[st]}')
        return "\n".join(lines) + "\n"
