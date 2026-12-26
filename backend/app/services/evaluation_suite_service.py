"""Owner-scoped service layer for reusable evaluation suites with merged-state validation."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import status
from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.providers import get_supported_provider_ids
from app.evaluations.schemas import (
    EvaluationSuiteCreate,
    EvaluationSuiteUpdate,
    EvaluatorConfig,
)
from app.models.evaluation_run import EvaluationRun
from app.models.evaluation_suite import EvaluationSuite


def _suite_not_found() -> AppError:
    return AppError(
        "Evaluation suite not found",
        code="evaluation_suite_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _validate_merged_suite_state(
    *,
    evaluators: list[dict],
    judge_provider: str | None,
    judge_model: str | None,
    judge_temperature: float | None,
    judge_max_tokens: int | None,
) -> None:
    has_provider = bool(judge_provider)
    has_model = bool(judge_model and judge_model.strip())
    if has_provider != has_model:
        raise AppError(
            "judge_provider and judge_model must both be set or both be null.",
            code="invalid_judge_config",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if has_provider and judge_provider not in get_supported_provider_ids():
        raise AppError(
            f"Unsupported judge_provider '{judge_provider}'.",
            code="invalid_judge_config",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    enabled_judges = [
        ev
        for ev in evaluators
        if ev.get("evaluator_type") == "llm_judge" and ev.get("enabled", True)
    ]
    if len(enabled_judges) > 1:
        raise AppError(
            "At most one enabled 'llm_judge' evaluator is allowed per suite.",
            code="invalid_judge_config",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if enabled_judges and not has_provider:
        raise AppError(
            "Enabled 'llm_judge' evaluator requires judge_provider and judge_model.",
            code="invalid_judge_config",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if not has_provider and (judge_temperature is not None or judge_max_tokens is not None):
        raise AppError(
            "judge_temperature and judge_max_tokens require a configured judge model.",
            code="invalid_judge_config",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )


class EvaluationSuiteService:
    """Manages reusable evaluation suites with strict merged-state judge validation."""

    def __init__(self, *, session: AsyncSession) -> None:
        self._session = session

    async def create_suite(self, *, owner_id: UUID, data: EvaluationSuiteCreate) -> EvaluationSuite:
        suite = EvaluationSuite(
            owner_id=owner_id,
            name=data.name,
            description=data.description,
            version=1,
            evaluators_json=[ev.model_dump(mode="json") for ev in data.evaluators],
            thresholds_json=data.thresholds.model_dump(mode="json"),
            judge_provider=data.judge_provider,
            judge_model=data.judge_model,
            judge_temperature=data.judge_temperature,
            judge_max_tokens=data.judge_max_tokens,
        )
        self._session.add(suite)
        await self._session.commit()
        await self._session.refresh(suite)
        return suite

    async def list_suites(
        self, *, owner_id: UUID, limit: int = 20, offset: int = 0
    ) -> tuple[list[EvaluationSuite], int]:
        total = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(EvaluationSuite)
                    .where(EvaluationSuite.owner_id == owner_id)
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self._session.execute(
                    select(EvaluationSuite)
                    .where(EvaluationSuite.owner_id == owner_id)
                    .order_by(desc(EvaluationSuite.updated_at), desc(EvaluationSuite.id))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def get_suite(self, *, owner_id: UUID, suite_id: UUID) -> EvaluationSuite:
        stmt = select(EvaluationSuite).where(
            EvaluationSuite.id == suite_id,
            EvaluationSuite.owner_id == owner_id,
        )
        suite = (await self._session.execute(stmt)).scalar_one_or_none()
        if suite is None:
            raise _suite_not_found()
        return suite

    async def update_suite(
        self, *, owner_id: UUID, suite_id: UUID, data: EvaluationSuiteUpdate
    ) -> EvaluationSuite:
        suite = await self.get_suite(owner_id=owner_id, suite_id=suite_id)

        merged_evaluators = (
            [ev.model_dump(mode="json") for ev in data.evaluators]
            if data.evaluators is not None
            else list(suite.evaluators_json)
        )
        merged_provider = (
            data.judge_provider
            if "judge_provider" in data.model_fields_set
            else suite.judge_provider
        )
        merged_model = (
            data.judge_model if "judge_model" in data.model_fields_set else suite.judge_model
        )
        merged_temp = (
            data.judge_temperature
            if "judge_temperature" in data.model_fields_set
            else suite.judge_temperature
        )
        merged_max_tokens = (
            data.judge_max_tokens
            if "judge_max_tokens" in data.model_fields_set
            else suite.judge_max_tokens
        )

        # Ensure every evaluator entry remains schema-valid before saving.
        for ev_dict in merged_evaluators:
            EvaluatorConfig.model_validate(ev_dict)

        _validate_merged_suite_state(
            evaluators=merged_evaluators,
            judge_provider=merged_provider,
            judge_model=merged_model,
            judge_temperature=merged_temp,
            judge_max_tokens=merged_max_tokens,
        )

        if data.name is not None:
            suite.name = data.name
        if "description" in data.model_fields_set:
            suite.description = data.description
        if data.evaluators is not None:
            suite.evaluators_json = merged_evaluators
        if data.thresholds is not None:
            suite.thresholds_json = data.thresholds.model_dump(mode="json")
        suite.judge_provider = merged_provider
        suite.judge_model = merged_model
        suite.judge_temperature = merged_temp
        suite.judge_max_tokens = merged_max_tokens
        suite.version += 1
        suite.updated_at = datetime.now(UTC)
        await self._session.commit()
        await self._session.refresh(suite)
        return suite

    async def delete_suite(self, *, owner_id: UUID, suite_id: UUID) -> None:
        suite = await self.get_suite(owner_id=owner_id, suite_id=suite_id)
        # Explicitly detach nullable historical references for SQLite compatibility.
        await self._session.execute(
            update(EvaluationRun)
            .where(
                EvaluationRun.suite_id == suite.id,
                EvaluationRun.owner_id == owner_id,
            )
            .values(suite_id=None)
        )
        await self._session.delete(suite)
        await self._session.commit()
