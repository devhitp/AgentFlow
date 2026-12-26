"""Explicit allowlisted evaluator registry (zero dynamic imports)."""

from __future__ import annotations

from app.evaluations.evaluators.base import Evaluator, EvaluatorMetadata
from app.evaluations.evaluators.deterministic import (
    ContainsEvaluator,
    ExactMatchEvaluator,
    JsonSchemaEvaluator,
    JsonValidEvaluator,
    LatencyBudgetEvaluator,
    NotContainsEvaluator,
    RagGroundednessRefEvaluator,
    TokenBudgetEvaluator,
    ToolArgumentsEvaluator,
    ToolSelectionEvaluator,
    WorkflowReliabilityEvaluator,
    WorkflowStatusEvaluator,
)
from app.evaluations.evaluators.llm_judge import JUDGE_VERSION


class DuplicateEvaluatorError(ValueError):
    """Raised when registering an evaluator type that already exists."""


class UnknownEvaluatorError(KeyError):
    """Raised when requesting an unregistered evaluator type."""


class EvaluatorRegistry:
    """Stores explicitly registered deterministic evaluators."""

    def __init__(self) -> None:
        self._evaluators: dict[str, Evaluator] = {}

    def register(self, evaluator: Evaluator) -> None:
        key = evaluator.evaluator_type.strip()
        if not key:
            raise ValueError("Evaluator type cannot be empty")
        if key in self._evaluators:
            raise DuplicateEvaluatorError(f"Evaluator '{key}' is already registered")
        self._evaluators[key] = evaluator

    def get(self, evaluator_type: str) -> Evaluator:
        ev = self._evaluators.get(evaluator_type)
        if ev is None:
            raise UnknownEvaluatorError(f"Evaluator '{evaluator_type}' is not registered")
        return ev

    def has(self, evaluator_type: str) -> bool:
        return evaluator_type in self._evaluators

    def list_metadata(self) -> list[EvaluatorMetadata]:
        items = [
            EvaluatorMetadata(
                evaluator_type=ev.evaluator_type,
                version=ev.version,
                description=ev.description,
                deterministic=ev.deterministic,
                requires_judge=False,
                config_schema=ev.config_schema(),
            )
            for ev in self._evaluators.values()
        ]
        items.append(
            EvaluatorMetadata(
                evaluator_type="llm_judge",
                version=JUDGE_VERSION,
                description="Optional prompt-injection-resistant LLM-as-a-Judge evaluator.",
                deterministic=False,
                requires_judge=True,
                config_schema={
                    "type": "object",
                    "properties": {
                        "rubric": {"type": "string"},
                        "pass_threshold": {"type": "number", "minimum": 0, "maximum": 1},
                    },
                    "additionalProperties": False,
                },
            )
        )
        return sorted(items, key=lambda m: m.evaluator_type)


def create_default_evaluator_registry() -> EvaluatorRegistry:
    registry = EvaluatorRegistry()
    for ev in (
        ExactMatchEvaluator(),
        ContainsEvaluator(),
        NotContainsEvaluator(),
        JsonValidEvaluator(),
        JsonSchemaEvaluator(),
        ToolSelectionEvaluator(),
        ToolArgumentsEvaluator(),
        LatencyBudgetEvaluator(),
        TokenBudgetEvaluator(),
        WorkflowStatusEvaluator(),
        WorkflowReliabilityEvaluator(),
        RagGroundednessRefEvaluator(),
    ):
        registry.register(ev)
    return registry
