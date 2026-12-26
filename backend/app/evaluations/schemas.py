"""Strict Pydantic schemas and contracts for Sprint 10 evaluation & benchmarking.

All request/configuration models enforce ``extra="forbid"`` and reject arbitrary
dynamic code/import fields. Evaluator identifiers are validated against an explicit
allowlist.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from datetime import datetime
from types import MappingProxyType
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.core.providers import get_supported_provider_ids
from app.models.evaluation_case_result import EvalCaseResultStatus
from app.models.evaluation_dataset import DatasetTargetType
from app.models.evaluation_job import EvalJobStatus
from app.models.evaluation_run import EvalRunStatus, EvalTargetType

DEFAULT_MAX_INPUT_BYTES = 16384
DEFAULT_MAX_OUTPUT_BYTES = 32768
# Dataset-authoring inline import limit (intentionally separate from single-run limit of 100).
MAX_INLINE_CASES = 200
MAX_EVALUATORS_PER_SUITE = 25
MAX_TAGS_PER_DATASET = 20
MAX_CASE_KEY_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}\Z")
_IDEMPOTENCY_KEY_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{7,127}\Z")

EvaluatorType = Literal[
    "exact_match",
    "contains",
    "not_contains",
    "json_valid",
    "json_schema",
    "tool_selection",
    "tool_arguments",
    "workflow_status",
    "workflow_reliability",
    "latency_budget",
    "token_budget",
    "rag_groundedness_ref",
    "llm_judge",
]

ALLOWED_EVALUATOR_TYPES: tuple[str, ...] = (
    "exact_match",
    "contains",
    "not_contains",
    "json_valid",
    "json_schema",
    "tool_selection",
    "tool_arguments",
    "workflow_status",
    "workflow_reliability",
    "latency_budget",
    "token_budget",
    "rag_groundedness_ref",
    "llm_judge",
)


def validate_idempotency_key_value(value: Any) -> str | None:
    """Validate an idempotency key string (body field or HTTP header)."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("idempotency_key must be a string")
    if not _IDEMPOTENCY_KEY_PATTERN.fullmatch(value):
        raise ValueError(
            "idempotency_key must be 8-128 ASCII characters starting with alphanumeric "
            "and containing only letters, digits, '_', '.', ':', or '-'"
        )
    return value


ReproducibilityLevel = Literal[
    "config_and_data_frozen",
    "reference_backed_mutable",
]

_FORBIDDEN_CONFIG_KEYS: frozenset[str] = frozenset(
    {
        "python_code",
        "code",
        "script",
        "eval",
        "exec",
        "callable",
        "import_path",
        "module",
        "module_path",
        "class_path",
        "__import__",
    }
)


def _check_utf8_byte_limit(value: str | None, *, max_bytes: int, field_name: str) -> str | None:
    if value is None:
        return None
    if len(value.encode("utf-8")) > max_bytes:
        raise ValueError(f"{field_name} exceeds maximum allowed size ({max_bytes} bytes)")
    return value


def _check_no_forbidden_keys(value: Any, *, field_name: str) -> None:
    if isinstance(value, Mapping):
        for key, val in value.items():
            if isinstance(key, str) and key.lower() in _FORBIDDEN_CONFIG_KEYS:
                raise ValueError(f"{field_name} must not contain forbidden key '{key}'")
            _check_no_forbidden_keys(val, field_name=field_name)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_no_forbidden_keys(item, field_name=field_name)


def _check_finite_json_values(value: Any, *, field_name: str) -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{field_name} must not contain non-finite float values (NaN/Infinity)")
    elif isinstance(value, Mapping):
        for val in value.values():
            _check_finite_json_values(val, field_name=field_name)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_finite_json_values(item, field_name=field_name)


def _normalize_expected_tools(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    cleaned = [item.strip() for item in value if item.strip()]
    return cleaned or None


def _normalize_tags(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    deduped = list(dict.fromkeys(tag.strip().lower() for tag in value if tag.strip()))
    return deduped or None


def _deep_freeze_value(value: Any) -> Any:
    """Recursively convert dicts/lists into read-only MappingProxyType/tuple containers."""
    if isinstance(value, Mapping):
        return MappingProxyType({k: _deep_freeze_value(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_deep_freeze_value(item) for item in value)
    return value


def _deep_unfreeze_value(value: Any) -> Any:
    """Recursively convert MappingProxyType/tuple containers back to plain dict/list."""
    if isinstance(value, Mapping):
        return {k: _deep_unfreeze_value(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_deep_unfreeze_value(item) for item in value]
    return value


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# Evaluator & Suite contracts
# ---------------------------------------------------------------------------


class EvaluatorConfig(_StrictModel):
    """Declarative configuration for a single allowlisted evaluator."""

    evaluator_type: EvaluatorType
    name: str | None = Field(default=None, min_length=1, max_length=64)
    weight: float = Field(default=1.0, gt=0.0, le=10.0)
    enabled: bool = True
    required: bool = False
    config: dict[str, Any] = Field(default_factory=dict)

    @field_validator("config")
    @classmethod
    def validate_config_safe(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_no_forbidden_keys(value, field_name="config")
        _check_finite_json_values(value, field_name="config")
        return value


class SuiteThresholds(_StrictModel):
    """Pass/regression thresholds applied at case and run aggregation levels."""

    min_case_score: float = Field(default=0.5, ge=0.0, le=1.0)
    min_pass_rate: float = Field(default=0.8, ge=0.0, le=1.0)
    max_regression_drop: float = Field(default=0.05, ge=0.0, le=1.0)
    on_judge_error: Literal["error", "skip"] = "error"


class EvaluationSuiteCreate(_StrictModel):
    """Request schema for creating a reusable evaluation suite."""

    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    evaluators: list[EvaluatorConfig] = Field(min_length=1, max_length=MAX_EVALUATORS_PER_SUITE)
    thresholds: SuiteThresholds = Field(default_factory=SuiteThresholds)
    judge_provider: str | None = Field(default=None, max_length=32)
    judge_model: str | None = Field(default=None, min_length=1, max_length=120)
    judge_temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    judge_max_tokens: int | None = Field(default=None, ge=64, le=4096)

    @field_validator("judge_provider")
    @classmethod
    def validate_judge_provider(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if normalized not in get_supported_provider_ids():
            allowed = ", ".join(get_supported_provider_ids())
            raise ValueError(f"judge_provider must be one of: {allowed}")
        return normalized

    @model_validator(mode="after")
    def validate_judge_pairing(self) -> EvaluationSuiteCreate:
        has_provider = self.judge_provider is not None
        has_model = self.judge_model is not None
        if has_provider != has_model:
            raise ValueError("judge_provider and judge_model must both be set or both be omitted")
        enabled_judges = [
            ev for ev in self.evaluators if ev.evaluator_type == "llm_judge" and ev.enabled
        ]
        if len(enabled_judges) > 1:
            raise ValueError("At most one enabled 'llm_judge' evaluator is allowed per suite")
        if enabled_judges and not has_provider:
            raise ValueError(
                "Enabled 'llm_judge' evaluator requires judge_provider and judge_model"
            )
        if not has_provider and (
            self.judge_temperature is not None or self.judge_max_tokens is not None
        ):
            raise ValueError("judge_temperature and judge_max_tokens require a judge model")
        return self


class EvaluationSuiteUpdate(_StrictModel):
    """Partial update schema for an existing evaluation suite."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    evaluators: list[EvaluatorConfig] | None = Field(
        default=None, min_length=1, max_length=MAX_EVALUATORS_PER_SUITE
    )
    thresholds: SuiteThresholds | None = None
    judge_provider: str | None = Field(default=None, max_length=32)
    judge_model: str | None = Field(default=None, min_length=1, max_length=120)
    judge_temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    judge_max_tokens: int | None = Field(default=None, ge=64, le=4096)

    @field_validator("judge_provider")
    @classmethod
    def validate_judge_provider(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if normalized not in get_supported_provider_ids():
            allowed = ", ".join(get_supported_provider_ids())
            raise ValueError(f"judge_provider must be one of: {allowed}")
        return normalized


class EvaluationSuiteResponse(BaseModel):
    """Public response representation of an evaluation suite."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    version: int
    evaluators_json: list[dict[str, Any]]
    thresholds_json: dict[str, Any] | None
    judge_provider: str | None
    judge_model: str | None
    judge_temperature: float | None
    judge_max_tokens: int | None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Dataset & Case contracts
# ---------------------------------------------------------------------------


class EvaluationCaseCreate(_StrictModel):
    """Request schema for creating a single benchmark test case."""

    case_key: str = Field(min_length=1, max_length=64)
    category: str | None = Field(default=None, min_length=1, max_length=64)
    input_message: str = Field(min_length=1)
    expected_output: str | None = None
    expected_tools: list[str] | None = Field(default=None, max_length=32)
    expected_tool_args: dict[str, Any] | None = None
    expected_workflow_status: str | None = Field(default=None, min_length=1, max_length=32)
    reference_context: str | None = None
    metadata_json: dict[str, Any] | None = None
    is_active: bool = True
    sequence_number: int = Field(default=1, ge=1, le=10000)

    @field_validator("case_key")
    @classmethod
    def validate_case_key(cls, value: str) -> str:
        if not MAX_CASE_KEY_PATTERN.fullmatch(value):
            raise ValueError(
                "case_key must start with alphanumeric and contain only "
                "letters, digits, '_', '.', or '-'"
            )
        return value

    @field_validator("input_message")
    @classmethod
    def validate_input_size(cls, value: str) -> str:
        checked = _check_utf8_byte_limit(
            value, max_bytes=DEFAULT_MAX_INPUT_BYTES, field_name="input_message"
        )
        assert checked is not None
        return checked

    @field_validator("expected_output", "reference_context")
    @classmethod
    def validate_output_size(cls, value: str | None) -> str | None:
        return _check_utf8_byte_limit(
            value, max_bytes=DEFAULT_MAX_OUTPUT_BYTES, field_name="expected text"
        )

    @field_validator("expected_tools")
    @classmethod
    def validate_expected_tools(cls, value: list[str] | None) -> list[str] | None:
        return _normalize_expected_tools(value)

    @field_validator("expected_tool_args", "metadata_json")
    @classmethod
    def validate_safe_dicts(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None:
            _check_no_forbidden_keys(value, field_name="case metadata")
            _check_finite_json_values(value, field_name="case metadata")
        return value


class EvaluationCaseUpdate(_StrictModel):
    """Partial update schema for an existing benchmark test case."""

    category: str | None = Field(default=None, min_length=1, max_length=64)
    input_message: str | None = Field(default=None, min_length=1)
    expected_output: str | None = None
    expected_tools: list[str] | None = Field(default=None, max_length=32)
    expected_tool_args: dict[str, Any] | None = None
    expected_workflow_status: str | None = Field(default=None, min_length=1, max_length=32)
    reference_context: str | None = None
    metadata_json: dict[str, Any] | None = None
    is_active: bool | None = None
    sequence_number: int | None = Field(default=None, ge=1, le=10000)

    @field_validator("input_message")
    @classmethod
    def validate_input_size(cls, value: str | None) -> str | None:
        return _check_utf8_byte_limit(
            value, max_bytes=DEFAULT_MAX_INPUT_BYTES, field_name="input_message"
        )

    @field_validator("expected_output", "reference_context")
    @classmethod
    def validate_output_size(cls, value: str | None) -> str | None:
        return _check_utf8_byte_limit(
            value, max_bytes=DEFAULT_MAX_OUTPUT_BYTES, field_name="expected text"
        )

    @field_validator("expected_tools")
    @classmethod
    def validate_expected_tools(cls, value: list[str] | None) -> list[str] | None:
        return _normalize_expected_tools(value)

    @field_validator("expected_tool_args", "metadata_json")
    @classmethod
    def validate_safe_dicts(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None:
            _check_no_forbidden_keys(value, field_name="case metadata")
            _check_finite_json_values(value, field_name="case metadata")
        return value


class EvaluationCaseResponse(BaseModel):
    """Public response representation of a benchmark test case."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    owner_id: UUID
    case_key: str
    category: str | None
    input_message: str
    expected_output: str | None
    expected_tools_json: list[str] | None
    expected_tool_args_json: dict[str, Any] | None
    expected_workflow_status: str | None
    reference_context: str | None
    metadata_json: dict[str, Any] | None
    is_active: bool
    sequence_number: int
    created_at: datetime
    updated_at: datetime


class EvaluationDatasetCreate(_StrictModel):
    """Request schema for creating a dataset with optional inline test cases."""

    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    target_type: DatasetTargetType = "agent"
    tags: list[str] | None = Field(default=None, max_length=MAX_TAGS_PER_DATASET)
    cases: list[EvaluationCaseCreate] = Field(default_factory=list, max_length=MAX_INLINE_CASES)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: list[str] | None) -> list[str] | None:
        return _normalize_tags(value)

    @model_validator(mode="after")
    def validate_unique_case_keys(self) -> EvaluationDatasetCreate:
        seen: set[str] = set()
        for case in self.cases:
            if case.case_key in seen:
                raise ValueError(f"Duplicate case_key '{case.case_key}' in dataset")
            seen.add(case.case_key)
        return self


class EvaluationDatasetUpdate(_StrictModel):
    """Partial update schema for dataset metadata."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    target_type: DatasetTargetType | None = None
    tags: list[str] | None = Field(default=None, max_length=MAX_TAGS_PER_DATASET)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: list[str] | None) -> list[str] | None:
        return _normalize_tags(value)


class EvaluationDatasetResponse(BaseModel):
    """Public response representation of an evaluation dataset."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    target_type: DatasetTargetType
    version: int
    tags_json: list[str] | None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Snapshot metadata contracts
# ---------------------------------------------------------------------------


class SnapshotMetadata(_StrictModel):
    """Explicit reproducibility metadata and limitations for an evaluation run."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    schema_version: Literal["1.0"] = "1.0"
    config_hash: str = Field(min_length=64, max_length=64)
    data_hash: str = Field(min_length=64, max_length=64)
    combined_hash: str = Field(min_length=64, max_length=64)
    reproducibility_level: ReproducibilityLevel
    mutable_dependencies: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    captured_at: datetime

    @field_serializer("mutable_dependencies", "limitations")
    def _serialize_tuples(self, value: tuple[str, ...]) -> list[str]:
        return list(value)


class SnapshotBundle(BaseModel):
    """Deeply immutable separated configuration snapshot, data snapshot, and metadata.

    Nested mappings are stored as ``MappingProxyType`` and sequences as ``tuple`` so
    in-place mutation raises ``TypeError`` / ``AttributeError`` and never invalidates
    the recorded SHA-256 digests. Call ``model_dump(mode="json")`` or
    ``to_plain_dicts()`` for JSON-serializable plain ``dict`` / ``list`` structures.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, arbitrary_types_allowed=True)

    config_snapshot: Mapping[str, Any]
    data_snapshot: Mapping[str, Any]
    snapshot_meta: SnapshotMetadata

    @field_validator("config_snapshot", "data_snapshot", mode="before")
    @classmethod
    def _freeze_snapshot_mapping(cls, value: Any) -> Mapping[str, Any]:
        if not isinstance(value, Mapping):
            raise ValueError("snapshot payload must be a mapping")
        return _deep_freeze_value(value)

    @field_serializer("config_snapshot", "data_snapshot")
    def _serialize_snapshot_mapping(self, value: Mapping[str, Any]) -> dict[str, Any]:
        return _deep_unfreeze_value(value)

    def to_plain_dicts(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return detached JSON-serializable plain dict copies of config and data snapshots."""
        return (
            _deep_unfreeze_value(self.config_snapshot),
            _deep_unfreeze_value(self.data_snapshot),
        )


# ---------------------------------------------------------------------------
# Run, Case Result & Job contracts
# ---------------------------------------------------------------------------


class EvaluationRunCreate(_StrictModel):
    """Request schema to submit a durable batch evaluation run."""

    target_type: EvalTargetType
    target_id: UUID
    dataset_id: UUID
    suite_id: UUID
    label: str | None = Field(default=None, min_length=1, max_length=120)
    idempotency_key: str | None = None

    @field_validator("idempotency_key", mode="before")
    @classmethod
    def validate_idempotency_key(cls, value: Any) -> Any:
        return validate_idempotency_key_value(value)


class EvaluationRunResponse(BaseModel):
    """Public status and snapshot summary for an evaluation run."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    dataset_id: UUID | None
    suite_id: UUID | None
    target_type: EvalTargetType
    target_id: UUID
    label: str | None
    config_hash: str
    data_hash: str
    config_snapshot_json: dict[str, Any]
    data_snapshot_json: dict[str, Any]
    snapshot_meta_json: dict[str, Any]
    status: EvalRunStatus
    total_cases: int
    completed_cases: int
    passed_cases: int
    failed_cases: int
    error_cases: int
    summary_metrics_json: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    cancel_requested_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class EvaluationCaseResultResponse(BaseModel):
    """Public per-case evaluation outcome and telemetry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: UUID
    case_id: UUID | None
    owner_id: UUID
    case_key: str
    category: str | None
    status: EvalCaseResultStatus
    input_message: str
    expected_snapshot_json: dict[str, Any] | None
    actual_output: str | None
    actual_model_name: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    duration_ms: int | None
    tool_calls_json: list[dict[str, Any]] | None
    retrieval_metadata_json: dict[str, Any] | None
    evaluator_results_json: list[dict[str, Any]] | None
    judge_results_json: dict[str, Any] | None
    overall_score: float | None
    passed: bool | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class EvaluationJobResponse(BaseModel):
    """Public operational representation of a durable evaluation job."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: UUID
    owner_id: UUID
    status: EvalJobStatus
    attempt_count: int
    max_attempts: int
    worker_id: str | None
    lease_expires_at: datetime | None
    heartbeat_at: datetime | None
    available_at: datetime
    last_error_code: str | None
    last_error_message: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
