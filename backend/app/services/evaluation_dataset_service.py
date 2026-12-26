"""Owner-scoped service layer for evaluation datasets and benchmark test cases."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import status
from sqlalchemy import desc, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.evaluations.schemas import (
    EvaluationCaseCreate,
    EvaluationCaseUpdate,
    EvaluationDatasetCreate,
    EvaluationDatasetUpdate,
)
from app.models.evaluation_case import EvaluationCase
from app.models.evaluation_case_result import EvaluationCaseResult
from app.models.evaluation_dataset import EvaluationDataset
from app.models.evaluation_run import EvaluationRun


def _dataset_not_found() -> AppError:
    return AppError(
        "Evaluation dataset not found",
        code="evaluation_dataset_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _case_not_found() -> AppError:
    return AppError(
        "Evaluation case not found",
        code="evaluation_case_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


class EvaluationDatasetService:
    """Manages owner-scoped datasets and cases with SQLite-safe historical detachment."""

    def __init__(self, *, session: AsyncSession) -> None:
        self._session = session

    async def create_dataset(
        self, *, owner_id: UUID, data: EvaluationDatasetCreate
    ) -> tuple[EvaluationDataset, int]:
        ds = EvaluationDataset(
            owner_id=owner_id,
            name=data.name,
            description=data.description,
            target_type=data.target_type,
            version=1,
            tags_json=data.tags,
        )
        self._session.add(ds)
        await self._session.flush()

        for idx, case_data in enumerate(data.cases, start=1):
            seq = (
                case_data.sequence_number
                if "sequence_number" in case_data.model_fields_set
                else idx
            )
            self._session.add(
                EvaluationCase(
                    dataset_id=ds.id,
                    owner_id=owner_id,
                    case_key=case_data.case_key,
                    category=case_data.category,
                    input_message=case_data.input_message,
                    expected_output=case_data.expected_output,
                    expected_tools_json=case_data.expected_tools,
                    expected_tool_args_json=case_data.expected_tool_args,
                    expected_workflow_status=case_data.expected_workflow_status,
                    reference_context=case_data.reference_context,
                    metadata_json=case_data.metadata_json,
                    is_active=case_data.is_active,
                    sequence_number=seq,
                )
            )
        await self._session.commit()
        await self._session.refresh(ds)
        return ds, len(data.cases)

    async def list_datasets(
        self, *, owner_id: UUID, limit: int = 20, offset: int = 0
    ) -> tuple[list[tuple[EvaluationDataset, int]], int]:
        total = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(EvaluationDataset)
                    .where(EvaluationDataset.owner_id == owner_id)
                )
            ).scalar_one()
        )
        case_count_subq = (
            select(
                EvaluationCase.dataset_id,
                func.count(EvaluationCase.id).label("case_count"),
            )
            .where(EvaluationCase.owner_id == owner_id)
            .group_by(EvaluationCase.dataset_id)
            .subquery()
        )
        stmt = (
            select(
                EvaluationDataset,
                func.coalesce(case_count_subq.c.case_count, 0),
            )
            .outerjoin(case_count_subq, case_count_subq.c.dataset_id == EvaluationDataset.id)
            .where(EvaluationDataset.owner_id == owner_id)
            .order_by(desc(EvaluationDataset.updated_at), desc(EvaluationDataset.id))
            .limit(limit)
            .offset(offset)
        )
        rows = [(ds, int(cnt)) for ds, cnt in (await self._session.execute(stmt)).all()]
        return rows, total

    async def get_dataset(self, *, owner_id: UUID, dataset_id: UUID) -> EvaluationDataset:
        stmt = select(EvaluationDataset).where(
            EvaluationDataset.id == dataset_id,
            EvaluationDataset.owner_id == owner_id,
        )
        ds = (await self._session.execute(stmt)).scalar_one_or_none()
        if ds is None:
            raise _dataset_not_found()
        return ds

    async def get_dataset_with_case_count(
        self, *, owner_id: UUID, dataset_id: UUID
    ) -> tuple[EvaluationDataset, int]:
        ds = await self.get_dataset(owner_id=owner_id, dataset_id=dataset_id)
        case_count = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(EvaluationCase)
                    .where(
                        EvaluationCase.dataset_id == ds.id,
                        EvaluationCase.owner_id == owner_id,
                    )
                )
            ).scalar_one()
        )
        return ds, case_count

    async def update_dataset(
        self, *, owner_id: UUID, dataset_id: UUID, data: EvaluationDatasetUpdate
    ) -> EvaluationDataset:
        ds = await self.get_dataset(owner_id=owner_id, dataset_id=dataset_id)
        if data.name is not None:
            ds.name = data.name
        if "description" in data.model_fields_set:
            ds.description = data.description
        if data.target_type is not None:
            ds.target_type = data.target_type
        if "tags" in data.model_fields_set:
            ds.tags_json = data.tags
        ds.updated_at = datetime.now(UTC)
        await self._session.commit()
        await self._session.refresh(ds)
        return ds

    async def delete_dataset(self, *, owner_id: UUID, dataset_id: UUID) -> None:
        ds = await self.get_dataset(owner_id=owner_id, dataset_id=dataset_id)
        # Explicitly detach nullable historical references for SQLite parity
        # (SQLite lacks PostgreSQL column-list ON DELETE SET NULL (<col>)).
        case_ids = list(
            (
                await self._session.execute(
                    select(EvaluationCase.id).where(
                        EvaluationCase.dataset_id == ds.id,
                        EvaluationCase.owner_id == owner_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        if case_ids:
            await self._session.execute(
                update(EvaluationCaseResult)
                .where(
                    EvaluationCaseResult.case_id.in_(case_ids),
                    EvaluationCaseResult.owner_id == owner_id,
                )
                .values(case_id=None)
            )
        await self._session.execute(
            update(EvaluationRun)
            .where(
                EvaluationRun.dataset_id == ds.id,
                EvaluationRun.owner_id == owner_id,
            )
            .values(dataset_id=None)
        )
        await self._session.delete(ds)
        await self._session.commit()

    async def list_cases(
        self, *, owner_id: UUID, dataset_id: UUID, limit: int = 100, offset: int = 0
    ) -> tuple[list[EvaluationCase], int]:
        await self.get_dataset(owner_id=owner_id, dataset_id=dataset_id)
        total = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(EvaluationCase)
                    .where(
                        EvaluationCase.dataset_id == dataset_id,
                        EvaluationCase.owner_id == owner_id,
                    )
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self._session.execute(
                    select(EvaluationCase)
                    .where(
                        EvaluationCase.dataset_id == dataset_id,
                        EvaluationCase.owner_id == owner_id,
                    )
                    .order_by(EvaluationCase.sequence_number.asc(), EvaluationCase.case_key.asc())
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def add_cases(
        self,
        *,
        owner_id: UUID,
        dataset_id: UUID,
        cases: list[EvaluationCaseCreate],
    ) -> list[EvaluationCase]:
        ds = await self.get_dataset(owner_id=owner_id, dataset_id=dataset_id)
        created: list[EvaluationCase] = []
        max_seq = int(
            (
                await self._session.execute(
                    select(func.coalesce(func.max(EvaluationCase.sequence_number), 0)).where(
                        EvaluationCase.dataset_id == ds.id,
                        EvaluationCase.owner_id == owner_id,
                    )
                )
            ).scalar_one()
        )
        try:
            for offset_idx, data in enumerate(cases, start=1):
                seq = (
                    data.sequence_number
                    if "sequence_number" in data.model_fields_set
                    else (max_seq + offset_idx)
                )
                row = EvaluationCase(
                    dataset_id=ds.id,
                    owner_id=owner_id,
                    case_key=data.case_key,
                    category=data.category,
                    input_message=data.input_message,
                    expected_output=data.expected_output,
                    expected_tools_json=data.expected_tools,
                    expected_tool_args_json=data.expected_tool_args,
                    expected_workflow_status=data.expected_workflow_status,
                    reference_context=data.reference_context,
                    metadata_json=data.metadata_json,
                    is_active=data.is_active,
                    sequence_number=seq,
                )
                self._session.add(row)
                created.append(row)
            ds.version += 1
            ds.updated_at = datetime.now(UTC)
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise AppError(
                "A test case with that case_key already exists in this dataset.",
                code="duplicate_case_key",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        for row in created:
            await self._session.refresh(row)
        return created

    async def update_case(
        self,
        *,
        owner_id: UUID,
        dataset_id: UUID,
        case_id: UUID,
        data: EvaluationCaseUpdate,
    ) -> EvaluationCase:
        ds = await self.get_dataset(owner_id=owner_id, dataset_id=dataset_id)
        stmt = select(EvaluationCase).where(
            EvaluationCase.id == case_id,
            EvaluationCase.dataset_id == ds.id,
            EvaluationCase.owner_id == owner_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise _case_not_found()

        field_map = {
            "category": "category",
            "input_message": "input_message",
            "expected_output": "expected_output",
            "expected_tools": "expected_tools_json",
            "expected_tool_args": "expected_tool_args_json",
            "expected_workflow_status": "expected_workflow_status",
            "reference_context": "reference_context",
            "metadata_json": "metadata_json",
            "is_active": "is_active",
            "sequence_number": "sequence_number",
        }
        for schema_field, attr_name in field_map.items():
            if schema_field in data.model_fields_set:
                val = getattr(data, schema_field)
                if (
                    schema_field in ("input_message", "is_active", "sequence_number")
                    and val is None
                ):
                    continue
                setattr(row, attr_name, val)
        now = datetime.now(UTC)
        row.updated_at = now
        ds.version += 1
        ds.updated_at = now
        await self._session.commit()
        await self._session.refresh(row)
        return row

    async def delete_case(self, *, owner_id: UUID, dataset_id: UUID, case_id: UUID) -> None:
        ds = await self.get_dataset(owner_id=owner_id, dataset_id=dataset_id)
        stmt = select(EvaluationCase).where(
            EvaluationCase.id == case_id,
            EvaluationCase.dataset_id == ds.id,
            EvaluationCase.owner_id == owner_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise _case_not_found()

        # Detach historical case results explicitly for SQLite compatibility.
        await self._session.execute(
            update(EvaluationCaseResult)
            .where(
                EvaluationCaseResult.case_id == row.id,
                EvaluationCaseResult.owner_id == owner_id,
            )
            .values(case_id=None)
        )
        await self._session.delete(row)
        ds.version += 1
        ds.updated_at = datetime.now(UTC)
        await self._session.commit()
