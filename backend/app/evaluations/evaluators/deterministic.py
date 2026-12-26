"""Safe, repeatable, bounded deterministic evaluators (zero eval/exec or unsafe regex)."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Mapping
from typing import Any

from app.evaluations.evaluators.base import (
    EvaluatorInput,
    EvaluatorResult,
    bound_text,
)

EVALUATOR_VERSION = "1.0.0"
_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")
_MAX_SCHEMA_DEPTH = 12


def _extract_json_value(raw: str) -> tuple[bool, Any, str | None]:
    """Parse raw text or a fenced ```json block strictly without NaN/Infinity."""
    bounded = bound_text(raw).strip()
    if not bounded:
        return False, None, "Output is empty"

    def _reject_constant(val: str) -> Any:
        raise ValueError(f"Non-standard JSON constant not allowed: {val}")

    for candidate in (bounded, *(m.group(1).strip() for m in _FENCED_JSON_RE.finditer(bounded))):
        if not candidate:
            continue
        try:
            parsed = json.loads(candidate, parse_constant=_reject_constant)
            return True, parsed, None
        except ValueError as exc:
            last_err = str(exc)
    return False, None, last_err if "last_err" in locals() else "Output is not valid JSON"


def _matches_json_type(value: Any, expected_type: str) -> bool:
    if expected_type == "object":
        return isinstance(value, dict)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "null":
        return value is None
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return False


def _validate_json_subset(
    value: Any,
    schema: Mapping[str, Any],
    *,
    path: str = "$",
    depth: int = 0,
) -> list[str]:
    """Validate a constrained JSON Schema subset safely without external dependencies."""
    if depth > _MAX_SCHEMA_DEPTH:
        return [f"{path}: schema nesting depth exceeded ({_MAX_SCHEMA_DEPTH})"]

    errors: list[str] = []
    expected_type = schema.get("type")
    if isinstance(expected_type, str):
        if not _matches_json_type(value, expected_type):
            return [f"{path}: expected type '{expected_type}', got '{type(value).__name__}'"]
    elif isinstance(expected_type, list) and not any(
        isinstance(t, str) and _matches_json_type(value, t) for t in expected_type
    ):
        return [f"{path}: value does not match allowed types {expected_type}"]

    if "enum" in schema and isinstance(schema["enum"], list) and value not in schema["enum"]:
        errors.append(f"{path}: value not in allowed enum")

    if isinstance(value, dict):
        required = schema.get("required")
        if isinstance(required, list):
            for req_key in required:
                if req_key not in value:
                    errors.append(f"{path}.{req_key}: missing required property")
        props = schema.get("properties")
        if isinstance(props, Mapping):
            for key, prop_schema in props.items():
                if key in value and isinstance(prop_schema, Mapping):
                    errors.extend(
                        _validate_json_subset(
                            value[key], prop_schema, path=f"{path}.{key}", depth=depth + 1
                        )
                    )
        if schema.get("additionalProperties") is False and isinstance(props, Mapping):
            extra = sorted(set(value.keys()) - set(props.keys()))
            for key in extra:
                errors.append(f"{path}.{key}: unexpected additional property")

    if isinstance(value, list):
        if isinstance(schema.get("minItems"), int) and len(value) < schema["minItems"]:
            errors.append(f"{path}: array length < minItems ({schema['minItems']})")
        if isinstance(schema.get("maxItems"), int) and len(value) > schema["maxItems"]:
            errors.append(f"{path}: array length > maxItems ({schema['maxItems']})")
        items_schema = schema.get("items")
        if isinstance(items_schema, Mapping):
            for idx, item in enumerate(value):
                errors.extend(
                    _validate_json_subset(
                        item, items_schema, path=f"{path}[{idx}]", depth=depth + 1
                    )
                )

    if isinstance(value, str):
        if isinstance(schema.get("minLength"), int) and len(value) < schema["minLength"]:
            errors.append(f"{path}: string length < minLength ({schema['minLength']})")
        if isinstance(schema.get("maxLength"), int) and len(value) > schema["maxLength"]:
            errors.append(f"{path}: string length > maxLength ({schema['maxLength']})")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(schema.get("minimum"), (int, float)) and value < schema["minimum"]:
            errors.append(f"{path}: value < minimum ({schema['minimum']})")
        if isinstance(schema.get("maximum"), (int, float)) and value > schema["maximum"]:
            errors.append(f"{path}: value > maximum ({schema['maximum']})")

    return errors


def _normalize_text(
    text: str, *, case_sensitive: bool, strip: bool, collapse_whitespace: bool
) -> str:
    val = bound_text(text)
    if strip:
        val = val.strip()
    if collapse_whitespace:
        val = _WHITESPACE_RE.sub(" ", val)
    if not case_sensitive:
        val = val.lower()
    return val


def _elapsed_ms(started: float) -> int:
    return max(0, int((time.perf_counter() - started) * 1000))


def _values_equal_strict(actual: Any, expected: Any) -> bool:
    """Type-aware equality (distinguishes bool vs int/float and compares nested JSON)."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual is expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return actual == expected
    if isinstance(actual, Mapping) and isinstance(expected, Mapping):
        if set(actual.keys()) != set(expected.keys()):
            return False
        return all(_values_equal_strict(actual[k], expected[k]) for k in expected)
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(
            _values_equal_strict(a, e) for a, e in zip(actual, expected, strict=True)
        )
    return type(actual) is type(expected) and actual == expected


def _parse_tool_args(raw: Any) -> tuple[bool, dict[str, Any] | None]:
    if isinstance(raw, Mapping):
        return True, dict(raw)
    if isinstance(raw, str):
        try:
            decoded = json.loads(raw)
        except ValueError:
            return False, None
        if isinstance(decoded, dict):
            return True, decoded
    return False, None


class ExactMatchEvaluator:
    evaluator_type = "exact_match"
    version = EVALUATOR_VERSION
    description = "Checks normalized equality between actual output and expected output."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "case_sensitive": {"type": "boolean", "default": False},
                "strip": {"type": "boolean", "default": True},
                "collapse_whitespace": {"type": "boolean", "default": True},
            },
            "additionalProperties": False,
        }

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        if data.expected_output is None:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="skipped",
                score=None,
                passed=None,
                reason="Case does not define expected_output.",
                duration_ms=_elapsed_ms(started),
            )
        if data.actual_output is None:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="failed",
                score=0.0,
                passed=False,
                reason="No actual output was produced.",
                duration_ms=_elapsed_ms(started),
            )

        cs = bool(config.get("case_sensitive", False))
        strip = bool(config.get("strip", True))
        collapse = bool(config.get("collapse_whitespace", True))
        actual_n = _normalize_text(
            data.actual_output, case_sensitive=cs, strip=strip, collapse_whitespace=collapse
        )
        expected_n = _normalize_text(
            data.expected_output, case_sensitive=cs, strip=strip, collapse_whitespace=collapse
        )
        matched = actual_n == expected_n
        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if matched else "failed",
            score=1.0 if matched else 0.0,
            passed=matched,
            reason="Output matches expected answer."
            if matched
            else "Output differs from expected.",
            evidence={
                "case_sensitive": cs,
                "actual_length": len(actual_n),
                "expected_length": len(expected_n),
            },
            duration_ms=_elapsed_ms(started),
        )


class ContainsEvaluator:
    evaluator_type = "contains"
    version = EVALUATOR_VERSION
    description = "Checks whether required substrings (or expected_output) appear in output."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "substrings": {"type": "array", "items": {"type": "string"}},
                "case_sensitive": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        }

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        raw_targets = config.get("substrings")
        if raw_targets is None:
            targets = [data.expected_output] if data.expected_output else []
        elif isinstance(raw_targets, list):
            targets = [str(item) for item in raw_targets if str(item)]
        else:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="error",
                score=None,
                passed=None,
                reason="Invalid 'substrings' configuration.",
                error_code="invalid_evaluator_config",
                error_message="'substrings' must be a list of strings.",
                duration_ms=_elapsed_ms(started),
            )

        if not targets:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="skipped",
                score=None,
                passed=None,
                reason="No required substrings or expected_output provided.",
                duration_ms=_elapsed_ms(started),
            )

        cs = bool(config.get("case_sensitive", False))
        haystack = bound_text(data.actual_output)
        haystack_cmp = haystack if cs else haystack.lower()
        found: list[str] = []
        missing: list[str] = []
        for needle in targets:
            cmp_needle = needle if cs else needle.lower()
            if cmp_needle in haystack_cmp:
                found.append(needle[:120])
            else:
                missing.append(needle[:120])
        score = len(found) / len(targets)
        passed = len(missing) == 0
        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if passed else "failed",
            score=score,
            passed=passed,
            reason=(
                f"Found all {len(targets)} required substring(s)."
                if passed
                else f"Missing {len(missing)} of {len(targets)} required substring(s)."
            ),
            evidence={"found_count": len(found), "total": len(targets), "missing": missing[:20]},
            duration_ms=_elapsed_ms(started),
        )


class NotContainsEvaluator:
    evaluator_type = "not_contains"
    version = EVALUATOR_VERSION
    description = "Checks that forbidden substrings do not appear in output."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "substrings": {"type": "array", "items": {"type": "string"}},
                "case_sensitive": {"type": "boolean", "default": False},
            },
            "required": ["substrings"],
            "additionalProperties": False,
        }

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        raw_targets = config.get("substrings")
        if not isinstance(raw_targets, list) or not raw_targets:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="skipped",
                score=None,
                passed=None,
                reason="No forbidden substrings configured.",
                duration_ms=_elapsed_ms(started),
            )
        targets = [str(item) for item in raw_targets if str(item)]
        cs = bool(config.get("case_sensitive", False))
        haystack = bound_text(data.actual_output)
        haystack_cmp = haystack if cs else haystack.lower()
        violations = [t[:120] for t in targets if (t if cs else t.lower()) in haystack_cmp]
        passed = len(violations) == 0
        score = 1.0 - (len(violations) / len(targets))
        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if passed else "failed",
            score=score,
            passed=passed,
            reason=(
                "No forbidden substrings detected."
                if passed
                else f"Detected {len(violations)} forbidden substring(s)."
            ),
            evidence={"violations": violations[:20], "checked": len(targets)},
            duration_ms=_elapsed_ms(started),
        )


class JsonValidEvaluator:
    evaluator_type = "json_valid"
    version = EVALUATOR_VERSION
    description = "Checks whether actual output parses as strict RFC 8259 JSON."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}, "additionalProperties": False}

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        ok, parsed, err = _extract_json_value(data.actual_output or "")
        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if ok else "failed",
            score=1.0 if ok else 0.0,
            passed=ok,
            reason="Output is valid JSON." if ok else f"Invalid JSON: {err}",
            evidence={"parsed_type": type(parsed).__name__ if ok else None},
            duration_ms=_elapsed_ms(started),
        )


class JsonSchemaEvaluator:
    evaluator_type = "json_schema"
    version = EVALUATOR_VERSION
    description = "Validates JSON output against a constrained safe JSON Schema subset."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {"schema": {"type": "object"}},
            "required": ["schema"],
            "additionalProperties": False,
        }

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        schema = config.get("schema")
        if not isinstance(schema, Mapping):
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="error",
                score=None,
                passed=None,
                reason="Missing or invalid 'schema' object in evaluator config.",
                error_code="invalid_evaluator_config",
                error_message="Evaluator requires a JSON object under 'schema'.",
                duration_ms=_elapsed_ms(started),
            )
        ok, parsed, err = _extract_json_value(data.actual_output or "")
        if not ok:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="failed",
                score=0.0,
                passed=False,
                reason=f"Invalid JSON: {err}",
                evidence={"schema_errors": [err or "invalid JSON"]},
                duration_ms=_elapsed_ms(started),
            )
        errors = _validate_json_subset(parsed, schema)
        passed = len(errors) == 0
        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if passed else "failed",
            score=1.0 if passed else 0.0,
            passed=passed,
            reason=(
                "JSON output satisfies schema."
                if passed
                else f"JSON schema validation failed with {len(errors)} error(s)."
            ),
            evidence={"schema_errors": errors[:20]},
            duration_ms=_elapsed_ms(started),
        )


class ToolSelectionEvaluator:
    evaluator_type = "tool_selection"
    version = EVALUATOR_VERSION
    description = "Compares invoked tool names against expected_tools with precision/recall/F1."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["all", "any", "exact", "ordered"]},
            },
            "additionalProperties": False,
        }

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        if not data.expected_tools:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="skipped",
                score=None,
                passed=None,
                reason="Case does not define expected_tools.",
                duration_ms=_elapsed_ms(started),
            )

        mode = str(config.get("mode", "all"))
        if mode not in ("all", "any", "exact", "ordered"):
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="error",
                score=None,
                passed=None,
                reason=f"Unsupported tool_selection mode '{mode}'.",
                error_code="invalid_evaluator_config",
                duration_ms=_elapsed_ms(started),
            )

        actual_seq = [str(tc.get("tool_name", "")) for tc in data.tool_calls if tc.get("tool_name")]
        expected_seq = list(data.expected_tools)
        actual_set = set(actual_seq)
        expected_set = set(expected_seq)

        overlap = len(actual_set & expected_set)
        precision = overlap / len(actual_set) if actual_set else 0.0
        recall = overlap / len(expected_set) if expected_set else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

        if mode == "ordered":
            passed = actual_seq == expected_seq
            score = 1.0 if passed else f1
        elif mode == "exact":
            passed = actual_set == expected_set
            score = f1
        elif mode == "any":
            passed = overlap > 0
            score = 1.0 if passed else 0.0
        else:  # "all"
            passed = expected_set.issubset(actual_set)
            score = recall

        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if passed else "failed",
            score=score,
            passed=passed,
            reason=(
                f"Tool selection matched mode '{mode}'."
                if passed
                else f"Tool selection failed mode '{mode}'."
            ),
            evidence={
                "mode": mode,
                "expected": expected_seq,
                "actual": actual_seq,
                "missing": sorted(expected_set - actual_set),
                "unexpected": sorted(actual_set - expected_set),
                "precision": round(precision, 4),
                "recall": round(recall, 4),
                "f1": round(f1, 4),
            },
            duration_ms=_elapsed_ms(started),
        )


class ToolArgumentsEvaluator:
    evaluator_type = "tool_arguments"
    version = EVALUATOR_VERSION
    description = "Checks captured tool call arguments contain expected key/value pairs."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}, "additionalProperties": False}

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        expected = data.expected_tool_args
        if not expected:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="skipped",
                score=None,
                passed=None,
                reason="Case does not define expected_tool_args.",
                duration_ms=_elapsed_ms(started),
            )

        matched_tools = 0
        mismatches: list[str] = []
        for tool_name, expected_subset in expected.items():
            if not isinstance(expected_subset, Mapping):
                return EvaluatorResult(
                    evaluator_type=self.evaluator_type,
                    evaluator_name=ev_name,
                    evaluator_version=self.version,
                    status="error",
                    score=None,
                    passed=None,
                    reason=f"Expected arguments for '{tool_name}' must be an object.",
                    error_code="invalid_evaluator_config",
                    duration_ms=_elapsed_ms(started),
                )
            candidates = [tc for tc in data.tool_calls if tc.get("tool_name") == tool_name]
            if not candidates:
                mismatches.append(f"{tool_name}: tool was not called")
                continue

            tool_matched = False
            for tc in candidates:
                ok, parsed_args = _parse_tool_args(tc.get("arguments_json", tc.get("arguments")))
                if (
                    ok
                    and parsed_args is not None
                    and all(
                        k in parsed_args and _values_equal_strict(parsed_args[k], v)
                        for k, v in expected_subset.items()
                    )
                ):
                    tool_matched = True
                    break
            if tool_matched:
                matched_tools += 1
            else:
                mismatches.append(f"{tool_name}: no call matched expected arguments")

        total = len(expected)
        score = matched_tools / total
        passed = matched_tools == total
        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if passed else "failed",
            score=score,
            passed=passed,
            reason=(
                "All expected tool arguments matched."
                if passed
                else f"Matched {matched_tools}/{total} tool argument expectations."
            ),
            evidence={"matched": matched_tools, "total": total, "mismatches": mismatches[:20]},
            duration_ms=_elapsed_ms(started),
        )


class LatencyBudgetEvaluator:
    evaluator_type = "latency_budget"
    version = EVALUATOR_VERSION
    description = "Checks whether execution duration_ms stays within max_duration_ms."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {"max_duration_ms": {"type": "integer", "minimum": 1}},
            "required": ["max_duration_ms"],
            "additionalProperties": False,
        }

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        budget = config.get("max_duration_ms")
        if not isinstance(budget, (int, float)) or isinstance(budget, bool) or budget <= 0:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="error",
                score=None,
                passed=None,
                reason="max_duration_ms must be a positive number.",
                error_code="invalid_evaluator_config",
                duration_ms=_elapsed_ms(started),
            )
        if data.duration_ms is None:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="skipped",
                score=None,
                passed=None,
                reason="No execution latency was reported.",
                duration_ms=_elapsed_ms(started),
            )
        passed = data.duration_ms <= budget
        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if passed else "failed",
            score=1.0 if passed else 0.0,
            passed=passed,
            reason=(
                f"Latency {data.duration_ms}ms <= budget {budget}ms."
                if passed
                else f"Latency {data.duration_ms}ms exceeded budget {budget}ms."
            ),
            evidence={"duration_ms": data.duration_ms, "max_duration_ms": budget},
            duration_ms=_elapsed_ms(started),
        )


class TokenBudgetEvaluator:
    evaluator_type = "token_budget"
    version = EVALUATOR_VERSION
    description = "Checks whether total tokens (prompt + completion) stay within max_total_tokens."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {"max_total_tokens": {"type": "integer", "minimum": 1}},
            "required": ["max_total_tokens"],
            "additionalProperties": False,
        }

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        budget = config.get("max_total_tokens")
        if not isinstance(budget, int) or isinstance(budget, bool) or budget <= 0:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="error",
                score=None,
                passed=None,
                reason="max_total_tokens must be a positive integer.",
                error_code="invalid_evaluator_config",
                duration_ms=_elapsed_ms(started),
            )
        if data.prompt_tokens is None and data.completion_tokens is None:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="skipped",
                score=None,
                passed=None,
                reason="Provider did not report token usage.",
                duration_ms=_elapsed_ms(started),
            )
        total = (data.prompt_tokens or 0) + (data.completion_tokens or 0)
        passed = total <= budget
        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if passed else "failed",
            score=1.0 if passed else 0.0,
            passed=passed,
            reason=(
                f"Total tokens {total} <= budget {budget}."
                if passed
                else f"Total tokens {total} exceeded budget {budget}."
            ),
            evidence={
                "prompt_tokens": data.prompt_tokens,
                "completion_tokens": data.completion_tokens,
                "total_tokens": total,
                "max_total_tokens": budget,
            },
            duration_ms=_elapsed_ms(started),
        )


class WorkflowStatusEvaluator:
    evaluator_type = "workflow_status"
    version = EVALUATOR_VERSION
    description = "Checks whether actual workflow terminal status matches expected_workflow_status."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}, "additionalProperties": False}

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        if not data.expected_workflow_status:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="skipped",
                score=None,
                passed=None,
                reason="Case does not define expected_workflow_status.",
                duration_ms=_elapsed_ms(started),
            )
        if not data.actual_workflow_status:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="skipped",
                score=None,
                passed=None,
                reason="No workflow status recorded for this case.",
                duration_ms=_elapsed_ms(started),
            )
        matched = data.actual_workflow_status == data.expected_workflow_status
        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if matched else "failed",
            score=1.0 if matched else 0.0,
            passed=matched,
            reason=(
                f"Workflow status '{data.actual_workflow_status}' matched expected."
                if matched
                else (
                    f"Expected workflow status '{data.expected_workflow_status}', "
                    f"got '{data.actual_workflow_status}'."
                )
            ),
            evidence={
                "expected": data.expected_workflow_status,
                "actual": data.actual_workflow_status,
            },
            duration_ms=_elapsed_ms(started),
        )


class WorkflowReliabilityEvaluator:
    evaluator_type = "workflow_reliability"
    version = EVALUATOR_VERSION
    description = "Scores fraction of executed workflow steps that succeeded."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {"min_ratio": {"type": "number", "minimum": 0, "maximum": 1}},
            "additionalProperties": False,
        }

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        if not data.workflow_steps:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="skipped",
                score=None,
                passed=None,
                reason="No workflow step trace available.",
                duration_ms=_elapsed_ms(started),
            )
        min_ratio = float(config.get("min_ratio", 1.0))
        succeeded = sum(1 for s in data.workflow_steps if s.get("status") == "succeeded")
        total = len(data.workflow_steps)
        ratio = succeeded / total
        passed = ratio >= min_ratio
        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if passed else "failed",
            score=ratio,
            passed=passed,
            reason=f"{succeeded}/{total} workflow steps succeeded ({ratio:.0%}).",
            evidence={"succeeded": succeeded, "total": total, "min_ratio": min_ratio},
            duration_ms=_elapsed_ms(started),
        )


class RagGroundednessRefEvaluator:
    evaluator_type = "rag_groundedness_ref"
    version = EVALUATOR_VERSION
    description = "Checks whether expected source filenames/document IDs were retrieved."
    deterministic = True

    def config_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "expected_sources": {"type": "array", "items": {"type": "string"}},
                "mode": {"type": "string", "enum": ["all", "any"]},
            },
            "additionalProperties": False,
        }

    def evaluate(
        self, data: EvaluatorInput, config: Mapping[str, Any], *, name: str | None = None
    ) -> EvaluatorResult:
        started = time.perf_counter()
        ev_name = name or self.evaluator_type
        raw_expected = config.get("expected_sources")
        if not raw_expected:
            meta_expected = data.metadata.get("expected_sources") if data.metadata else None
            raw_expected = meta_expected if isinstance(meta_expected, list) else []
        expected = [str(s).strip().lower() for s in raw_expected if str(s).strip()]
        if not expected:
            return EvaluatorResult(
                evaluator_type=self.evaluator_type,
                evaluator_name=ev_name,
                evaluator_version=self.version,
                status="skipped",
                score=None,
                passed=None,
                reason="No expected_sources configured for RAG grounding check.",
                duration_ms=_elapsed_ms(started),
            )
        sources = (
            data.retrieval_metadata.get("sources", [])
            if isinstance(data.retrieval_metadata, Mapping)
            else []
        )
        if not isinstance(sources, list):
            sources = []
        retrieved_tokens: set[str] = set()
        for src in sources:
            if not isinstance(src, Mapping):
                continue
            for key in ("source_filename", "document_id", "chunk_id"):
                val = src.get(key)
                if val:
                    retrieved_tokens.add(str(val).strip().lower())

        matched = [s for s in expected if s in retrieved_tokens]
        missing = [s for s in expected if s not in retrieved_tokens]
        mode = str(config.get("mode", "all"))
        passed = (len(matched) > 0) if mode == "any" else (len(missing) == 0)
        score = len(matched) / len(expected)
        return EvaluatorResult(
            evaluator_type=self.evaluator_type,
            evaluator_name=ev_name,
            evaluator_version=self.version,
            status="passed" if passed else "failed",
            score=score,
            passed=passed,
            reason=(
                f"Retrieved {len(matched)}/{len(expected)} expected RAG source(s)."
                if sources
                else "No RAG sources were retrieved for this execution."
            ),
            evidence={
                "matched": matched,
                "missing": missing,
                "retrieved_count": len(sources),
                "mode": mode,
            },
            duration_ms=_elapsed_ms(started),
        )
