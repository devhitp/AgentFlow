"""Core evaluator protocol, execution context, and standardized result contracts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

EvaluatorStatus = Literal["passed", "failed", "error", "skipped"]

MAX_EVALUATOR_TEXT_BYTES = 32768
MAX_REASON_LENGTH = 500


def bound_text(text: str | None, *, max_bytes: int = MAX_EVALUATOR_TEXT_BYTES) -> str:
    """Safely truncate text to a strict UTF-8 byte boundary."""
    if not text:
        return ""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore")


@dataclass(frozen=True, slots=True)
class EvaluatorInput:
    """Normalized read-only evidence passed to every evaluator."""

    case_key: str
    input_message: str
    actual_output: str | None = None
    expected_output: str | None = None
    expected_tools: tuple[str, ...] = ()
    expected_tool_args: Mapping[str, Any] | None = None
    expected_workflow_status: str | None = None
    actual_workflow_status: str | None = None
    workflow_steps: tuple[Mapping[str, Any], ...] = ()
    reference_context: str | None = None
    tool_calls: tuple[Mapping[str, Any], ...] = ()
    retrieval_metadata: Mapping[str, Any] | None = None
    duration_ms: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class EvaluatorResult:
    """Structured outcome returned by any deterministic or judge evaluator."""

    evaluator_type: str
    evaluator_name: str
    evaluator_version: str
    status: EvaluatorStatus
    score: float | None
    passed: bool | None
    reason: str
    evidence: dict[str, Any] = field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "evaluator_type": self.evaluator_type,
            "evaluator_name": self.evaluator_name,
            "evaluator_version": self.evaluator_version,
            "status": self.status,
            "score": round(self.score, 4) if self.score is not None else None,
            "passed": self.passed,
            "reason": self.reason[:MAX_REASON_LENGTH],
            "evidence": self.evidence,
            "error_code": self.error_code,
            "error_message": self.error_message[:MAX_REASON_LENGTH] if self.error_message else None,
            "duration_ms": max(0, int(self.duration_ms)),
        }


@dataclass(frozen=True, slots=True)
class EvaluatorMetadata:
    """Public descriptor exposed via the evaluator registry / API."""

    evaluator_type: str
    version: str
    description: str
    deterministic: bool
    requires_judge: bool
    config_schema: dict[str, Any]


class Evaluator(Protocol):
    """Protocol implemented by all built-in evaluators."""

    @property
    def evaluator_type(self) -> str: ...

    @property
    def version(self) -> str: ...

    @property
    def description(self) -> str: ...

    @property
    def deterministic(self) -> bool: ...

    def config_schema(self) -> dict[str, Any]: ...

    def evaluate(
        self,
        data: EvaluatorInput,
        config: Mapping[str, Any],
        *,
        name: str | None = None,
    ) -> EvaluatorResult: ...
