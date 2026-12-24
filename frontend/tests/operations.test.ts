import assert from "node:assert/strict";
import test from "node:test";

import {
  classifyDependencyTone,
  classifyWorkerTone,
  formatEventLabel,
} from "../src/lib/operations.ts";
import type { WorkerRecord } from "../src/types/operations.ts";

test("classifyDependencyTone maps all dependency statuses accurately", () => {
  assert.equal(classifyDependencyTone(undefined), "muted");
  assert.equal(classifyDependencyTone({ status: "ok", latency_ms: 4, detail: null }), "ok");
  assert.equal(
    classifyDependencyTone({ status: "degraded", latency_ms: null, detail: "disconnected" }),
    "warn"
  );
  assert.equal(
    classifyDependencyTone({ status: "unavailable", latency_ms: null, detail: "down" }),
    "error"
  );
  assert.equal(
    classifyDependencyTone({ status: "not_configured", latency_ms: null, detail: null }),
    "muted"
  );
});

test("classifyWorkerTone prioritizes stale workers as error", () => {
  const base: WorkerRecord = {
    worker_id: "w-1",
    status: "idle",
    reported_status: "idle",
    is_stale: false,
    concurrency: 2,
    current_job_id: null,
    current_execution_id: null,
    processed_jobs: 4,
    failed_jobs: 0,
    started_at: "2026-12-25T00:00:00Z",
    last_heartbeat_at: "2026-12-25T00:00:10Z",
    stopped_at: null,
  };

  assert.equal(classifyWorkerTone(base), "ok");
  assert.equal(classifyWorkerTone({ ...base, status: "busy" }), "ok");
  assert.equal(classifyWorkerTone({ ...base, status: "draining" }), "warn");
  assert.equal(classifyWorkerTone({ ...base, status: "stopped" }), "muted");
  assert.equal(classifyWorkerTone({ ...base, status: "busy", is_stale: true }), "error");
  assert.equal(classifyWorkerTone({ ...base, status: "stale" }), "error");
});

test("formatEventLabel replaces underscores with spaces", () => {
  assert.equal(formatEventLabel("execution_queued"), "execution queued");
  assert.equal(formatEventLabel("approval_requested"), "approval requested");
  assert.equal(formatEventLabel("node_completed"), "node completed");
});
