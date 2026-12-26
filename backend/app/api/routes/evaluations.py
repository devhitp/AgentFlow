"""Authenticated, owner-scoped REST API routes for Sprint 10 evaluation & benchmarking."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import (
    CurrentUser,
    EvaluationDatasetServiceDep,
    EvaluationRunServiceDep,
    EvaluationSuiteServiceDep,
    EvaluatorRegistryDep,
)
from app.core.errors import AppError
from app.evaluations.schemas import (
    MAX_INLINE_CASES,
    EvaluationCaseCreate,
    EvaluationCaseResponse,
    EvaluationCaseResultResponse,
    EvaluationCaseUpdate,
    EvaluationDatasetCreate,
    EvaluationDatasetResponse,
    EvaluationDatasetUpdate,
    EvaluationJobResponse,
    EvaluationRunCreate,
    EvaluationRunResponse,
    EvaluationSuiteCreate,
    EvaluationSuiteResponse,
    EvaluationSuiteUpdate,
    validate_idempotency_key_value,
)
from app.models.evaluation_case_result import EvalCaseResultStatus
from app.models.evaluation_run import EvalRunStatus

router = APIRouter(prefix="/evaluations", tags=["evaluations"])

DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100


class DatasetListItem(EvaluationDatasetResponse):
    case_count: int = 0


class DatasetListResponse(BaseModel):
    items: list[DatasetListItem]
    total: int
    limit: int
    offset: int


class CaseListResponse(BaseModel):
    items: list[EvaluationCaseResponse]
    total: int
    limit: int
    offset: int


class BulkCasesCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cases: list[EvaluationCaseCreate] = Field(min_length=1, max_length=MAX_INLINE_CASES)


class SuiteListResponse(BaseModel):
    items: list[EvaluationSuiteResponse]
    total: int
    limit: int
    offset: int


class RunListResponse(BaseModel):
    items: list[EvaluationRunResponse]
    total: int
    limit: int
    offset: int


class CaseResultListResponse(BaseModel):
    items: list[EvaluationCaseResultResponse]
    total: int
    limit: int
    offset: int


class CompareRunsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseline_run_id: UUID
    candidate_run_id: UUID
    score_delta_threshold: float = Field(default=0.05, ge=0.0, le=1.0)


# ---------------------------------------------------------------------------
# Evaluator Metadata
# ---------------------------------------------------------------------------


@router.get("/evaluators", summary="List built-in evaluators and configuration schemas")
async def list_evaluators(
    _current_user: CurrentUser,
    registry: EvaluatorRegistryDep,
) -> dict[str, Any]:
    items = [
        {
            "evaluator_type": m.evaluator_type,
            "version": m.version,
            "description": m.description,
            "deterministic": m.deterministic,
            "requires_judge": m.requires_judge,
            "config_schema": m.config_schema,
        }
        for m in registry.list_metadata()
    ]
    return {"items": items, "total": len(items)}


# ---------------------------------------------------------------------------
# Datasets & Cases
# ---------------------------------------------------------------------------


@router.post(
    "/datasets",
    response_model=DatasetListItem,
    status_code=status.HTTP_201_CREATED,
    summary="Create an owner-scoped evaluation dataset (with optional inline cases)",
)
async def create_dataset(
    payload: EvaluationDatasetCreate,
    current_user: CurrentUser,
    service: EvaluationDatasetServiceDep,
) -> DatasetListItem:
    ds, case_count = await service.create_dataset(owner_id=current_user.id, data=payload)
    base = EvaluationDatasetResponse.model_validate(ds)
    return DatasetListItem(**base.model_dump(), case_count=case_count)


@router.get(
    "/datasets",
    response_model=DatasetListResponse,
    summary="List owned evaluation datasets",
)
async def list_datasets(
    current_user: CurrentUser,
    service: EvaluationDatasetServiceDep,
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> DatasetListResponse:
    rows, total = await service.list_datasets(owner_id=current_user.id, limit=limit, offset=offset)
    items = [
        DatasetListItem(**EvaluationDatasetResponse.model_validate(ds).model_dump(), case_count=cnt)
        for ds, cnt in rows
    ]
    return DatasetListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/datasets/{dataset_id}",
    response_model=DatasetListItem,
    summary="Retrieve an owned evaluation dataset",
)
async def get_dataset(
    dataset_id: UUID,
    current_user: CurrentUser,
    service: EvaluationDatasetServiceDep,
) -> DatasetListItem:
    ds, case_count = await service.get_dataset_with_case_count(
        owner_id=current_user.id, dataset_id=dataset_id
    )
    base = EvaluationDatasetResponse.model_validate(ds)
    return DatasetListItem(**base.model_dump(), case_count=case_count)


@router.patch(
    "/datasets/{dataset_id}",
    response_model=EvaluationDatasetResponse,
    summary="Update owned evaluation dataset metadata",
)
async def update_dataset(
    dataset_id: UUID,
    payload: EvaluationDatasetUpdate,
    current_user: CurrentUser,
    service: EvaluationDatasetServiceDep,
) -> EvaluationDatasetResponse:
    ds = await service.update_dataset(owner_id=current_user.id, dataset_id=dataset_id, data=payload)
    return EvaluationDatasetResponse.model_validate(ds)


@router.delete(
    "/datasets/{dataset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an owned dataset while preserving historical evaluation runs",
)
async def delete_dataset(
    dataset_id: UUID,
    current_user: CurrentUser,
    service: EvaluationDatasetServiceDep,
) -> Response:
    await service.delete_dataset(owner_id=current_user.id, dataset_id=dataset_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/datasets/{dataset_id}/cases",
    response_model=CaseListResponse,
    summary="List test cases in an owned dataset",
)
async def list_dataset_cases(
    dataset_id: UUID,
    current_user: CurrentUser,
    service: EvaluationDatasetServiceDep,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> CaseListResponse:
    rows, total = await service.list_cases(
        owner_id=current_user.id, dataset_id=dataset_id, limit=limit, offset=offset
    )
    return CaseListResponse(
        items=[EvaluationCaseResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/datasets/{dataset_id}/cases",
    response_model=list[EvaluationCaseResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Add one or more test cases to an owned dataset",
)
async def add_dataset_cases(
    dataset_id: UUID,
    payload: BulkCasesCreateRequest,
    current_user: CurrentUser,
    service: EvaluationDatasetServiceDep,
) -> list[EvaluationCaseResponse]:
    created = await service.add_cases(
        owner_id=current_user.id, dataset_id=dataset_id, cases=payload.cases
    )
    return [EvaluationCaseResponse.model_validate(r) for r in created]


@router.patch(
    "/datasets/{dataset_id}/cases/{case_id}",
    response_model=EvaluationCaseResponse,
    summary="Update a test case in an owned dataset",
)
async def update_dataset_case(
    dataset_id: UUID,
    case_id: UUID,
    payload: EvaluationCaseUpdate,
    current_user: CurrentUser,
    service: EvaluationDatasetServiceDep,
) -> EvaluationCaseResponse:
    updated = await service.update_case(
        owner_id=current_user.id, dataset_id=dataset_id, case_id=case_id, data=payload
    )
    return EvaluationCaseResponse.model_validate(updated)


@router.delete(
    "/datasets/{dataset_id}/cases/{case_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a test case while preserving historical case results",
)
async def delete_dataset_case(
    dataset_id: UUID,
    case_id: UUID,
    current_user: CurrentUser,
    service: EvaluationDatasetServiceDep,
) -> Response:
    await service.delete_case(owner_id=current_user.id, dataset_id=dataset_id, case_id=case_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Suites
# ---------------------------------------------------------------------------


@router.post(
    "/suites",
    response_model=EvaluationSuiteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a reusable evaluation suite",
)
async def create_suite(
    payload: EvaluationSuiteCreate,
    current_user: CurrentUser,
    service: EvaluationSuiteServiceDep,
) -> EvaluationSuiteResponse:
    suite = await service.create_suite(owner_id=current_user.id, data=payload)
    return EvaluationSuiteResponse.model_validate(suite)


@router.get(
    "/suites",
    response_model=SuiteListResponse,
    summary="List owned evaluation suites",
)
async def list_suites(
    current_user: CurrentUser,
    service: EvaluationSuiteServiceDep,
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> SuiteListResponse:
    rows, total = await service.list_suites(owner_id=current_user.id, limit=limit, offset=offset)
    return SuiteListResponse(
        items=[EvaluationSuiteResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/suites/{suite_id}",
    response_model=EvaluationSuiteResponse,
    summary="Retrieve an owned evaluation suite",
)
async def get_suite(
    suite_id: UUID,
    current_user: CurrentUser,
    service: EvaluationSuiteServiceDep,
) -> EvaluationSuiteResponse:
    suite = await service.get_suite(owner_id=current_user.id, suite_id=suite_id)
    return EvaluationSuiteResponse.model_validate(suite)


@router.patch(
    "/suites/{suite_id}",
    response_model=EvaluationSuiteResponse,
    summary="Update an owned evaluation suite (with merged-state judge validation)",
)
async def update_suite(
    suite_id: UUID,
    payload: EvaluationSuiteUpdate,
    current_user: CurrentUser,
    service: EvaluationSuiteServiceDep,
) -> EvaluationSuiteResponse:
    suite = await service.update_suite(owner_id=current_user.id, suite_id=suite_id, data=payload)
    return EvaluationSuiteResponse.model_validate(suite)


@router.delete(
    "/suites/{suite_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an owned evaluation suite while preserving historical runs",
)
async def delete_suite(
    suite_id: UUID,
    current_user: CurrentUser,
    service: EvaluationSuiteServiceDep,
) -> Response:
    await service.delete_suite(owner_id=current_user.id, suite_id=suite_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Runs, Results, Jobs & Comparison
# ---------------------------------------------------------------------------


@router.post(
    "/runs",
    response_model=EvaluationRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit an isolated evaluation run to the durable evaluation queue",
)
async def submit_run(
    payload: EvaluationRunCreate,
    current_user: CurrentUser,
    service: EvaluationRunServiceDep,
    idempotency_key_header: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> EvaluationRunResponse:
    validated_header_key: str | None = None
    if idempotency_key_header is not None:
        stripped = idempotency_key_header.strip()
        try:
            validated_header_key = validate_idempotency_key_value(stripped)
        except ValueError as exc:
            raise AppError(
                str(exc),
                code="invalid_idempotency_key",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            ) from exc
    run = await service.enqueue_run(
        owner_id=current_user.id,
        data=payload,
        idempotency_key=validated_header_key,
    )
    return EvaluationRunResponse.model_validate(run)


@router.get(
    "/runs",
    response_model=RunListResponse,
    summary="List owned evaluation runs",
)
async def list_runs(
    current_user: CurrentUser,
    service: EvaluationRunServiceDep,
    target_id: UUID | None = None,
    dataset_id: UUID | None = None,
    run_status: Annotated[EvalRunStatus | None, Query(alias="status")] = None,
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> RunListResponse:
    rows, total = await service.list_runs(
        owner_id=current_user.id,
        target_id=target_id,
        dataset_id=dataset_id,
        run_status=run_status,
        limit=limit,
        offset=offset,
    )
    return RunListResponse(
        items=[EvaluationRunResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/runs/{run_id}",
    response_model=EvaluationRunResponse,
    summary="Retrieve an owned evaluation run and its snapshots/metrics",
)
async def get_run(
    run_id: UUID,
    current_user: CurrentUser,
    service: EvaluationRunServiceDep,
) -> EvaluationRunResponse:
    run = await service.get_run(owner_id=current_user.id, run_id=run_id)
    return EvaluationRunResponse.model_validate(run)


@router.get(
    "/runs/{run_id}/results",
    response_model=CaseResultListResponse,
    summary="List paginated per-case results for an owned evaluation run",
)
async def list_run_results(
    run_id: UUID,
    current_user: CurrentUser,
    service: EvaluationRunServiceDep,
    case_status: Annotated[EvalCaseResultStatus | None, Query(alias="status")] = None,
    passed: bool | None = None,
    category: str | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> CaseResultListResponse:
    rows, total = await service.list_case_results(
        owner_id=current_user.id,
        run_id=run_id,
        case_status=case_status,
        passed=passed,
        category=category,
        limit=limit,
        offset=offset,
    )
    return CaseResultListResponse(
        items=[EvaluationCaseResultResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/runs/{run_id}/cancel",
    response_model=EvaluationRunResponse,
    summary="Cancel a queued or running owned evaluation run",
)
async def cancel_run(
    run_id: UUID,
    current_user: CurrentUser,
    service: EvaluationRunServiceDep,
) -> EvaluationRunResponse:
    run = await service.cancel_run(owner_id=current_user.id, run_id=run_id)
    return EvaluationRunResponse.model_validate(run)


@router.get(
    "/runs/{run_id}/job",
    response_model=EvaluationJobResponse,
    summary="Inspect durable queue job state for an owned evaluation run",
)
async def get_run_job(
    run_id: UUID,
    current_user: CurrentUser,
    service: EvaluationRunServiceDep,
) -> EvaluationJobResponse:
    job = await service.get_run_job(owner_id=current_user.id, run_id=run_id)
    return EvaluationJobResponse.model_validate(job)


@router.post(
    "/compare",
    summary="Compare baseline and candidate owned evaluation runs",
)
async def compare_runs(
    payload: CompareRunsRequest,
    current_user: CurrentUser,
    service: EvaluationRunServiceDep,
) -> dict[str, Any]:
    return await service.compare_runs(
        owner_id=current_user.id,
        baseline_run_id=payload.baseline_run_id,
        candidate_run_id=payload.candidate_run_id,
        score_delta_threshold=payload.score_delta_threshold,
    )
