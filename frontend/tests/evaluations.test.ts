import assert from "node:assert/strict";
import test from "node:test";

import {
  classifyEvalStatusTone,
  formatPassRateDelta,
  formatScorePct,
  formatSignedDelta,
  isTerminalEvalRunStatus,
  shortHash,
} from "../src/lib/evaluations.ts";

test("isTerminalEvalRunStatus recognizes terminal vs active evaluation states", () => {
  assert.equal(isTerminalEvalRunStatus("queued"), false);
  assert.equal(isTerminalEvalRunStatus("running"), false);
  assert.equal(isTerminalEvalRunStatus("succeeded"), true);
  assert.equal(isTerminalEvalRunStatus("failed"), true);
  assert.equal(isTerminalEvalRunStatus("partial"), true);
  assert.equal(isTerminalEvalRunStatus("cancelled"), true);
});

test("classifyEvalStatusTone maps run, case, and comparison statuses accurately", () => {
  assert.equal(classifyEvalStatusTone("succeeded"), "ok");
  assert.equal(classifyEvalStatusTone("passed"), "ok");
  assert.equal(classifyEvalStatusTone("improved"), "ok");
  assert.equal(classifyEvalStatusTone("failed"), "error");
  assert.equal(classifyEvalStatusTone("error"), "error");
  assert.equal(classifyEvalStatusTone("regressed"), "error");
  assert.equal(classifyEvalStatusTone("partial"), "warn");
  assert.equal(classifyEvalStatusTone("incompatible"), "warn");
  assert.equal(classifyEvalStatusTone("error_changed"), "warn");
  assert.equal(classifyEvalStatusTone("error_unchanged"), "warn");
  assert.equal(classifyEvalStatusTone("interrupted_approval"), "warn");
  assert.equal(classifyEvalStatusTone("queued"), "info");
  assert.equal(classifyEvalStatusTone("running"), "info");
  assert.equal(classifyEvalStatusTone("cancelled"), "muted");
  assert.equal(classifyEvalStatusTone("skipped"), "muted");
  assert.equal(classifyEvalStatusTone("unchanged"), "muted");
});

test("formatting helpers handle null, non-finite, positive, zero, and negative values", () => {
  assert.equal(formatScorePct(null), "—");
  assert.equal(formatScorePct(undefined), "—");
  assert.equal(formatScorePct(Number.NaN), "—");
  assert.equal(formatScorePct(0.876), "88%");
  assert.equal(formatScorePct(0), "0%");

  assert.equal(formatSignedDelta(null), "—");
  assert.equal(formatSignedDelta(0, " ms"), "0 ms");
  assert.equal(formatSignedDelta(42, " ms"), "+42 ms");
  assert.equal(formatSignedDelta(-15, " ms"), "-15 ms");

  assert.equal(formatPassRateDelta(Number.POSITIVE_INFINITY), "—");
  assert.equal(formatPassRateDelta(0), "0%");
  assert.equal(formatPassRateDelta(0.125), "+12.5%");
  assert.equal(formatPassRateDelta(-0.25), "-25%");

  assert.equal(shortHash(null), "—");
  assert.equal(shortHash("abcdef0123456789ffff"), "abcdef012345");
});
