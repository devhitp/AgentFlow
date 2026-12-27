"""Focused regression tests for Sprint 10 post-audit hardening fixes."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from httpx2 import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings
from app.core.metrics import MetricsRegistry
from app.db.session import DatabaseManager
from app.evaluations.comparison import compare_evaluation_runs
from app.evaluations.evaluators.base import EvaluatorInput
from app.evaluations.evaluators.deterministic import ToolArgumentsEvaluator
from app.evaluations.evaluators.llm_judge import _escape_tag_content
from app.evaluations.queue import EvaluationJobQueue
from app.evaluations.runner import EvaluationRunLimits, EvaluationRunner
from app.evaluations.schemas import (
    EvaluationSuiteCreate,
    EvaluationSuiteUpdate,
    EvaluatorConfig,
)
from app.main import create_app
from app.models import (
    Base,
    EvaluationCaseResult,
    EvaluationJob,
    EvaluationRun,
    User,
)
from app.providers.base import ChatGenerationRequest, ChatGenerationResult, ProviderStatus
from app.services.agent import AgentService
from app.services.execution import AgentExecutionService
from app.services.tools import ToolBindingService
from app.tools import ToolExecutor, create_default_registry
from app.worker import WorkflowWorker
from app.workflows.queue import RetryPolicyConfig

TEST_JWT_SECRET = "test-only-jwt-secret-key-minimum-32-chars!"


def _make_settings(db_url: str, **overrides) -> Settings:
    return Settings(
        app_name="AgentFlow API",
        app_version="0.10.0",
        environment="test",
        debug=False,
        log_level="WARNING",
        database_url=db_url,
        jwt_secret_key=TEST_JWT_SECRET,
        worker_lease_duration_seconds=30.0,
        worker_max_attempts=2,
        worker_retry_base_seconds=0.1,
        allow_registration=True,
        **overrides,
    )


async def _auth_header(client: AsyncClient, email: str) -> dict[str, str]:
    r = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "StrongPassword123!"}
    )
    assert r.status_code == 201, r.text
    tok = (
        await client.post(
            "/api/v1/auth/login", json={"email": email, "password": "StrongPassword123!"}
        )
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


@dataclass
class _StubProvider:
    reply: str = "Paris"
    judge_reply: str = '{"score": 0.0, "passed": false, "reasoning": "Wrong.", "evidence": []}'
    delay_seconds: float = 0.0
    judge_delay_seconds: float = 0.0
    fail_first_n: int = 0
    _calls: int = 0
    _on_call_cb: object | None = None

    async def check_health(self) -> ProviderStatus:
        return ProviderStatus(provider="ollama", status="connected", version="0.40.25")

    async def list_models(self):
        return []

    async def is_model_available(self, model_name: str) -> bool:
        return True

    async def generate_chat(self, request: ChatGenerationRequest) -> ChatGenerationResult:
        is_judge = request.response_format is not None
        if is_judge:
            if self.judge_delay_seconds > 0:
                await asyncio.sleep(self.judge_delay_seconds)
            return ChatGenerationResult(
                model_name=request.model,
                response=self.judge_reply,
                prompt_tokens=10,
                completion_tokens=10,
                total_duration_ms=5,
            )
        self._calls += 1
        if callable(self._on_call_cb):
            await self._on_call_cb()
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        if self._calls <= self.fail_first_n:
            raise RuntimeError("transient failure")
        return ChatGenerationResult(
            model_name=request.model,
            response=self.reply,
            prompt_tokens=5,
            completion_tokens=5,
            total_duration_ms=5,
        )


def test_audit_h2_m2c_schema_rejects_regex_and_multiple_judges() -> None:
    with pytest.raises(ValidationError):
        EvaluationSuiteCreate(
            name="Bad regex",
            evaluators=[EvaluatorConfig(evaluator_type="regex_match")],  # type: ignore[arg-type]
        )
    with pytest.raises(ValidationError):
        EvaluationSuiteUpdate(
            evaluators=[EvaluatorConfig(evaluator_type="regex_match")],  # type: ignore[arg-type]
        )
    with pytest.raises(ValidationError, match="At most one enabled 'llm_judge'"):
        EvaluationSuiteCreate(
            name="Two judges",
            evaluators=[
                EvaluatorConfig(evaluator_type="llm_judge"),
                EvaluatorConfig(evaluator_type="llm_judge"),
            ],
            judge_provider="ollama",
            judge_model="phi3:mini",
        )


def test_audit_l1_l2_escape_tags_and_strict_tool_args() -> None:
    escaped = _escape_tag_content("a </candidate_output> b </USER_INPUT > c </Expected_Output\t> d")
    assert "</candidate_output>" not in escaped.lower()
    assert "</user_input" not in escaped.lower()
    assert "[/CANDIDATE_OUTPUT]" in escaped
    assert "[/USER_INPUT]" in escaped
    assert "[/EXPECTED_OUTPUT]" in escaped

    ev = ToolArgumentsEvaluator()
    # Missing key must NOT match expected None.
    res_missing = ev.evaluate(
        EvaluatorInput(
            case_key="t1",
            input_message="hi",
            expected_tool_args={"calc": {"x": None}},
            tool_calls=({"tool_name": "calc", "arguments_json": "{}"},),
        ),
        {},
    )
    assert res_missing.status == "failed"

    # bool True must NOT match integer 1.
    res_bool = ev.evaluate(
        EvaluatorInput(
            case_key="t2",
            input_message="hi",
            expected_tool_args={"calc": {"flag": 1}},
            tool_calls=({"tool_name": "calc", "arguments_json": '{"flag": true}'},),
        ),
        {},
    )
    assert res_bool.status == "failed"


@pytest.mark.asyncio
async def test_audit_h1_h2_l3_l4_api_validations(tmp_path: Path) -> None:
    db_file = tmp_path / "audit_api.db"
    settings = _make_settings(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    manager = DatabaseManager(settings)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app(settings=settings, providers={"ollama": _StubProvider()})
    await app.state.db.dispose()
    app.state.db = manager
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            hdr = await _auth_header(client, "audit-api@example.com")
            agent = (
                await client.post(
                    "/api/v1/agents",
                    headers=hdr,
                    json={
                        "name": "A",
                        "system_prompt": "Concise.",
                        "provider": "ollama",
                        "model_name": "phi3:mini",
                    },
                )
            ).json()

            # L-3: explicit sequence_number=1 preserved; L-4: GET /datasets/{id} has case_count.
            ds = (
                await client.post(
                    "/api/v1/evaluations/datasets",
                    headers=hdr,
                    json={
                        "name": "SeqDS",
                        "cases": [
                            {"case_key": "k1", "input_message": "m1", "sequence_number": 5},
                            {"case_key": "k2", "input_message": "m2", "sequence_number": 1},
                        ],
                    },
                )
            ).json()
            assert ds["case_count"] == 2
            ds_get = (
                await client.get(f"/api/v1/evaluations/datasets/{ds['id']}", headers=hdr)
            ).json()
            assert ds_get["case_count"] == 2
            cases = (
                await client.get(f"/api/v1/evaluations/datasets/{ds['id']}/cases", headers=hdr)
            ).json()["items"]
            assert [(c["case_key"], c["sequence_number"]) for c in cases] == [
                ("k2", 1),
                ("k1", 5),
            ]

            # H-2: regex_match rejected via HTTP.
            bad_suite = await client.post(
                "/api/v1/evaluations/suites",
                headers=hdr,
                json={"name": "Bad", "evaluators": [{"evaluator_type": "regex_match"}]},
            )
            assert bad_suite.status_code == 422

            suite = (
                await client.post(
                    "/api/v1/evaluations/suites",
                    headers=hdr,
                    json={
                        "name": "Good",
                        "evaluators": [{"evaluator_type": "contains"}],
                    },
                )
            ).json()

            # H-1: invalid header rejected (422), conflicting header/body rejected (400).
            bad_hdr = await client.post(
                "/api/v1/evaluations/runs",
                headers={**hdr, "Idempotency-Key": "bad key! " + ("x" * 130)},
                json={
                    "target_type": "agent",
                    "target_id": agent["id"],
                    "dataset_id": ds["id"],
                    "suite_id": suite["id"],
                },
            )
            assert bad_hdr.status_code == 422

            conflict = await client.post(
                "/api/v1/evaluations/runs",
                headers={**hdr, "Idempotency-Key": "header-key-12345"},
                json={
                    "target_type": "agent",
                    "target_id": agent["id"],
                    "dataset_id": ds["id"],
                    "suite_id": suite["id"],
                    "idempotency_key": "body-key-67890",
                },
            )
            assert conflict.status_code == 400
            assert conflict.json()["error"]["code"] == "conflicting_idempotency_key"

            # Matching header + body succeeds idempotently.
            r1 = await client.post(
                "/api/v1/evaluations/runs",
                headers={**hdr, "Idempotency-Key": "same-key-123456"},
                json={
                    "target_type": "agent",
                    "target_id": agent["id"],
                    "dataset_id": ds["id"],
                    "suite_id": suite["id"],
                    "idempotency_key": "same-key-123456",
                },
            )
            assert r1.status_code == 202
    finally:
        await manager.dispose()


@pytest.mark.asyncio
async def test_audit_h3_m4_shutdown_retry_exhausted_sync_and_metrics(tmp_path: Path) -> None:
    db_file = tmp_path / "audit_queue.db"
    settings = _make_settings(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    manager = DatabaseManager(settings)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    try:
        async with manager.session_factory() as s:
            u = User(email="q@example.com", hashed_password="x", is_active=True)
            s.add(u)
            await s.flush()
            run = EvaluationRun(
                owner_id=u.id,
                target_type="agent",
                target_id=uuid4(),
                config_snapshot_json={},
                data_snapshot_json={"cases": []},
                snapshot_meta_json={},
                config_hash="a" * 64,
                data_hash="b" * 64,
                status="running",
            )
            s.add(run)
            await s.flush()
            q = EvaluationJobQueue(
                s,
                policy=RetryPolicyConfig(
                    lease_duration_seconds=30.0, max_attempts=2, retry_base_seconds=0.01
                ),
            )
            job = await q.enqueue_job(run_id=run.id, owner_id=u.id, commit=True)
            run_id, job_id = run.id, job.id

        # Shutdown cancellation is retryable.
        async with manager.session_factory() as s:
            q = EvaluationJobQueue(
                s,
                policy=RetryPolicyConfig(
                    lease_duration_seconds=30.0, max_attempts=2, retry_base_seconds=0.01
                ),
            )
            claimed = await q.claim_next_job(worker_id="w1")
            assert claimed is not None
            requeued, _att, _mx = await q.fail_or_retry_job(
                job_id=job_id,
                worker_id="w1",
                error_code="worker_shutdown_cancelled",
                error_message="shutdown",
            )
            assert requeued is True

        # Second expired lease exhausts max_attempts -> EvaluationRun transitions to 'failed'.
        async with manager.session_factory() as s:
            j = await s.get(EvaluationJob, job_id)
            assert j is not None
            j.status = "running"
            j.attempt_count = 2
            j.lease_expires_at = datetime.now(UTC) - timedelta(seconds=5)
            await s.commit()

        async with manager.session_factory() as s:
            q = EvaluationJobQueue(
                s, policy=RetryPolicyConfig(lease_duration_seconds=30.0, max_attempts=2)
            )
            req, fld = await q.recover_expired_leases()
            assert (req, fld) == (0, 1)
            r_after = await s.get(EvaluationRun, run_id)
            assert r_after is not None
            assert r_after.status == "failed"
            assert r_after.error_code == "worker_recovery_exhausted"

        # Verify WorkflowWorker wires its MetricsRegistry into EvaluationRunner.
        metrics = MetricsRegistry()
        worker = WorkflowWorker(
            settings=settings,
            db_manager=manager,
            providers={"ollama": _StubProvider()},
            metrics=metrics,
        )
        assert worker.metrics is metrics
    finally:
        await manager.dispose()


@pytest.mark.asyncio
async def test_audit_h4_m2_judge_timeout_required_cancel_and_retry(tmp_path: Path) -> None:
    db_file = tmp_path / "audit_runner.db"
    settings = _make_settings(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    manager = DatabaseManager(settings)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    def _exec_factory(session):
        agent_svc = AgentService(session=session)
        reg = create_default_registry()
        return AgentExecutionService(
            session=session,
            agent_service=agent_svc,
            providers={"ollama": active_provider},
            tool_binding_service=ToolBindingService(
                session=session, agent_service=agent_svc, registry=reg
            ),
            tool_registry=reg,
            tool_executor=ToolExecutor(reg),
        )

    try:
        async with manager.session_factory() as s:
            from app.models import Agent

            u = User(email="r@example.com", hashed_password="x", is_active=True)
            s.add(u)
            await s.flush()
            agent = Agent(
                owner_id=u.id,
                name="A",
                system_prompt="Be brief.",
                provider="ollama",
                model_name="phi3:mini",
                temperature=0.0,
                max_tokens=64,
                is_active=True,
            )
            s.add(agent)
            await s.flush()

            # 1) Required judge failing overrides passing deterministic evaluator.
            run_req = EvaluationRun(
                owner_id=u.id,
                target_type="agent",
                target_id=agent.id,
                config_snapshot_json={
                    "target": {"model_name": "phi3:mini"},
                    "suite": {
                        "evaluators": [
                            {"evaluator_type": "contains", "weight": 5.0, "enabled": True},
                            {
                                "evaluator_type": "llm_judge",
                                "weight": 1.0,
                                "enabled": True,
                                "required": True,
                            },
                        ],
                        "thresholds": {"min_case_score": 0.5, "on_judge_error": "skip"},
                        "judge": {"provider": "ollama", "model": "other-judge"},
                    },
                },
                data_snapshot_json={
                    "cases": [
                        {"case_key": "c1", "input_message": "capital?", "expected_output": "Paris"}
                    ]
                },
                snapshot_meta_json={},
                config_hash="1" * 64,
                data_hash="2" * 64,
                status="queued",
            )
            s.add(run_req)
            await s.commit()
            u_id, agent_id, run_req_id = u.id, agent.id, run_req.id

        active_provider = _StubProvider(
            reply="Paris",
            judge_reply='{"score": 0.0, "passed": false, "reasoning": "Bad.", "evidence": []}',
        )
        metrics = MetricsRegistry()
        runner = EvaluationRunner(
            session_factory=manager.session_factory,
            agent_exec_service_factory=_exec_factory,
            providers={"ollama": active_provider},
            limits=EvaluationRunLimits(case_timeout_seconds=0.15, judge_max_retries=0),
            metrics=metrics,
        )
        out = await runner.execute_run(run_id=run_req_id)
        assert out.status == "failed"
        async with manager.session_factory() as s:
            r_req = (
                await s.execute(
                    select(EvaluationCaseResult).where(EvaluationCaseResult.run_id == run_req_id)
                )
            ).scalar_one()
            assert r_req.status == "failed"
            assert r_req.overall_score is not None and r_req.overall_score > 0.5
            assert r_req.judge_results_json is not None
            assert r_req.judge_results_json["passed"] is False
        assert metrics.snapshot()["evaluations"]["runs_by_status"]["failed"] == 1

        # 2) Judge timeout cleanly recorded as judge_timeout.
        slow_provider = _StubProvider(reply="Paris", judge_delay_seconds=0.5)
        active_provider = slow_provider
        slow_runner = EvaluationRunner(
            session_factory=manager.session_factory,
            agent_exec_service_factory=_exec_factory,
            providers={"ollama": slow_provider},
            limits=EvaluationRunLimits(case_timeout_seconds=0.15, judge_max_retries=0),
            metrics=metrics,
        )
        async with manager.session_factory() as s:
            run_to = EvaluationRun(
                owner_id=u_id,
                target_type="agent",
                target_id=agent_id,
                config_snapshot_json={
                    "target": {"model_name": "phi3:mini"},
                    "suite": {
                        "evaluators": [
                            {"evaluator_type": "contains", "weight": 1.0, "enabled": True},
                            {
                                "evaluator_type": "llm_judge",
                                "weight": 1.0,
                                "enabled": True,
                                "required": True,
                            },
                        ],
                        "thresholds": {"min_case_score": 0.5, "on_judge_error": "skip"},
                        "judge": {"provider": "ollama", "model": "slow-judge"},
                    },
                },
                data_snapshot_json={
                    "cases": [
                        {"case_key": "c1", "input_message": "capital?", "expected_output": "Paris"}
                    ]
                },
                snapshot_meta_json={},
                config_hash="3" * 64,
                data_hash="4" * 64,
                status="queued",
            )
            s.add(run_to)
            await s.commit()
            run_to_id = run_to.id

        out_to = await slow_runner.execute_run(run_id=run_to_id)
        assert out_to.status == "failed"
        async with manager.session_factory() as s:
            res = (
                await s.execute(
                    select(EvaluationCaseResult).where(EvaluationCaseResult.run_id == run_to_id)
                )
            ).scalar_one()
            assert res.error_code == "judge_timeout", res.error_message
        assert metrics.snapshot()["evaluations"]["judge_errors"] >= 1

        # 3) Retry heals previously errored case and skips already-passed case.
        active_provider = _StubProvider(reply="Paris", fail_first_n=1)
        async with manager.session_factory() as s:
            run_ret = EvaluationRun(
                owner_id=u_id,
                target_type="agent",
                target_id=agent_id,
                config_snapshot_json={
                    "target": {"model_name": "phi3:mini"},
                    "suite": {
                        "evaluators": [{"evaluator_type": "contains", "weight": 1.0}],
                        "thresholds": {"min_case_score": 0.5},
                    },
                },
                data_snapshot_json={
                    "cases": [
                        {"case_key": "c_ok", "input_message": "q1", "expected_output": "Paris"},
                        {"case_key": "c_err", "input_message": "q2", "expected_output": "Paris"},
                    ]
                },
                snapshot_meta_json={},
                config_hash="5" * 64,
                data_hash="6" * 64,
                status="queued",
            )
            s.add(run_ret)
            await s.flush()
            s.add(
                EvaluationCaseResult(
                    run_id=run_ret.id,
                    owner_id=u_id,
                    case_key="c_ok",
                    status="passed",
                    input_message="q1",
                    overall_score=1.0,
                    passed=True,
                )
            )
            s.add(
                EvaluationCaseResult(
                    run_id=run_ret.id,
                    owner_id=u_id,
                    case_key="c_err",
                    status="error",
                    input_message="q2",
                    error_code="transient",
                )
            )
            await s.commit()
            run_ret_id = run_ret.id

        active_provider = _StubProvider(reply="Paris", fail_first_n=0)
        ret_runner = EvaluationRunner(
            session_factory=manager.session_factory,
            agent_exec_service_factory=_exec_factory,
            providers={"ollama": active_provider},
            limits=EvaluationRunLimits(case_timeout_seconds=5.0),
        )
        ret_out = await ret_runner.execute_run(run_id=run_ret_id)
        assert ret_out.status == "succeeded"
        assert ret_out.passed_cases == 2
        assert active_provider._calls == 1  # c_ok skipped, only c_err retried

        # 4) Cancel requested during agent inference skips judge and persists 'cancelled'.
        async with manager.session_factory() as s:
            run_cx = EvaluationRun(
                owner_id=u_id,
                target_type="agent",
                target_id=agent_id,
                config_snapshot_json={
                    "target": {"model_name": "phi3:mini"},
                    "suite": {
                        "evaluators": [
                            {"evaluator_type": "contains", "weight": 1.0},
                            {"evaluator_type": "llm_judge", "weight": 1.0},
                        ],
                        "judge": {"provider": "ollama", "model": "phi3:mini"},
                    },
                },
                data_snapshot_json={
                    "cases": [{"case_key": "c1", "input_message": "hi", "expected_output": "Paris"}]
                },
                snapshot_meta_json={},
                config_hash="7" * 64,
                data_hash="8" * 64,
                status="queued",
            )
            s.add(run_cx)
            await s.commit()
            run_cx_id = run_cx.id

        async def _cancel_now() -> None:
            async with manager.session_factory() as cs:
                rr = await cs.get(EvaluationRun, run_cx_id)
                assert rr is not None
                rr.cancel_requested_at = datetime.now(UTC)
                await cs.commit()

        active_provider = _StubProvider(reply="Paris", _on_call_cb=_cancel_now)
        cx_runner = EvaluationRunner(
            session_factory=manager.session_factory,
            agent_exec_service_factory=_exec_factory,
            providers={"ollama": active_provider},
            limits=EvaluationRunLimits(case_timeout_seconds=5.0),
        )
        cx_out = await cx_runner.execute_run(run_id=run_cx_id)
        assert cx_out.status == "cancelled"
        async with manager.session_factory() as s:
            c_row = (
                await s.execute(
                    select(EvaluationCaseResult).where(EvaluationCaseResult.run_id == run_cx_id)
                )
            ).scalar_one()
            assert c_row.status == "cancelled"
            assert c_row.judge_results_json is None
    finally:
        await manager.dispose()


def test_audit_m3_l11_comparison_judge_deltas_and_error_verdicts() -> None:
    uid = uuid4()
    base = EvaluationRun(
        id=uuid4(),
        owner_id=uid,
        target_type="agent",
        target_id=uuid4(),
        config_snapshot_json={"suite": {"v": 1}},
        data_snapshot_json={},
        snapshot_meta_json={},
        config_hash="a" * 64,
        data_hash="b" * 64,
        summary_metrics_json={"pass_rate": 0.5, "avg_overall_score": 0.5},
    )
    cand = EvaluationRun(
        id=uuid4(),
        owner_id=uid,
        target_type="agent",
        target_id=base.target_id,
        config_snapshot_json={"suite": {"v": 1}},
        data_snapshot_json={},
        snapshot_meta_json={},
        config_hash="a" * 64,
        data_hash="b" * 64,
        summary_metrics_json={"pass_rate": 0.5, "avg_overall_score": 0.5},
    )
    b_rows = [
        EvaluationCaseResult(
            run_id=base.id,
            owner_id=uid,
            case_key="c_imp",
            status="failed",
            input_message="x",
            overall_score=0.2,
            judge_results_json={"score": 0.2},
        ),
        EvaluationCaseResult(
            run_id=base.id,
            owner_id=uid,
            case_key="c_err",
            status="passed",
            input_message="y",
            overall_score=1.0,
            judge_results_json={"score": 1.0},
        ),
        EvaluationCaseResult(
            run_id=base.id,
            owner_id=uid,
            case_key="c_both_err",
            status="error",
            input_message="z",
        ),
    ]
    c_rows = [
        EvaluationCaseResult(
            run_id=cand.id,
            owner_id=uid,
            case_key="c_imp",
            status="passed",
            input_message="x",
            overall_score=0.9,
            judge_results_json={"score": 0.9},
        ),
        EvaluationCaseResult(
            run_id=cand.id,
            owner_id=uid,
            case_key="c_err",
            status="error",
            input_message="y",
        ),
        EvaluationCaseResult(
            run_id=cand.id,
            owner_id=uid,
            case_key="c_both_err",
            status="error",
            input_message="z",
        ),
    ]
    cmp = compare_evaluation_runs(
        baseline=base, baseline_results=b_rows, candidate=cand, candidate_results=c_rows
    )
    assert cmp["verdict"] == "regressed"
    assert cmp["counts"]["error_changed"] == 1
    assert cmp["counts"]["error_unchanged"] == 1
    by_key = {row["case_key"]: row for row in cmp["cases"]}
    assert by_key["c_both_err"]["change"] == "error_unchanged"
    assert by_key["c_imp"]["evaluator_deltas"]["llm_judge"] == 0.7


@pytest.mark.asyncio
async def test_f01_cancel_run_conditional_updates_and_races(tmp_path: Path) -> None:
    from app.core.errors import AppError
    from app.services.evaluation_dataset_service import EvaluationDatasetService
    from app.services.evaluation_run_service import EvaluationRunService
    from app.services.evaluation_suite_service import EvaluationSuiteService

    db_file = tmp_path / "f01_cancel.db"
    settings = _make_settings(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    manager = DatabaseManager(settings)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    def _run_service(session):
        agent_svc = AgentService(session=session)
        reg = create_default_registry()
        return EvaluationRunService(
            session=session,
            agent_service=agent_svc,
            tool_binding_service=ToolBindingService(
                session=session, agent_service=agent_svc, registry=reg
            ),
            tool_registry=reg,
            dataset_service=EvaluationDatasetService(session=session),
            suite_service=EvaluationSuiteService(session=session),
        )

    def _new_run(owner_id, status: str) -> EvaluationRun:
        return EvaluationRun(
            owner_id=owner_id,
            target_type="agent",
            target_id=uuid4(),
            config_snapshot_json={},
            data_snapshot_json={"cases": []},
            snapshot_meta_json={},
            config_hash="a" * 64,
            data_hash="b" * 64,
            status=status,
        )

    try:
        async with manager.session_factory() as s:
            u = User(email="f01@example.com", hashed_password="x", is_active=True)
            s.add(u)
            await s.flush()
            r_queued = _new_run(u.id, "queued")
            r_running = _new_run(u.id, "running")
            r_done = _new_run(u.id, "succeeded")
            r_failed = _new_run(u.id, "failed")
            r_race_done = _new_run(u.id, "running")
            r_race_start = _new_run(u.id, "queued")
            s.add_all([r_queued, r_running, r_done, r_failed, r_race_done, r_race_start])
            await s.flush()
            q_job = EvaluationJob(run_id=r_queued.id, owner_id=u.id, status="queued")
            s.add(q_job)
            await s.commit()
            uid = u.id
            ids = {
                "queued": r_queued.id,
                "running": r_running.id,
                "done": r_done.id,
                "failed": r_failed.id,
                "race_done": r_race_done.id,
                "race_start": r_race_start.id,
                "q_job": q_job.id,
            }

        # 1. Queued run cancels immediately and cancels its job; repeating is idempotent.
        async with manager.session_factory() as s:
            out = await _run_service(s).cancel_run(owner_id=uid, run_id=ids["queued"])
            assert out.status == "cancelled"
            assert out.cancel_requested_at is not None
            assert out.completed_at is not None
            job = await s.get(EvaluationJob, ids["q_job"])
            assert job is not None and job.status == "cancelled"
            again = await _run_service(s).cancel_run(owner_id=uid, run_id=ids["queued"])
            assert again.status == "cancelled"

        # 2. Running run records cancel_requested_at idempotently without overwriting status.
        async with manager.session_factory() as s:
            out1 = await _run_service(s).cancel_run(owner_id=uid, run_id=ids["running"])
            assert out1.status == "running"
            assert out1.cancel_requested_at is not None
            first_ts = out1.cancel_requested_at
            out2 = await _run_service(s).cancel_run(owner_id=uid, run_id=ids["running"])
            assert out2.status == "running"
            assert out2.cancel_requested_at == first_ts

        # 3 & 4. Succeeded and failed runs reject cancel (409) and keep cancel_requested_at=None.
        for key in ("done", "failed"):
            async with manager.session_factory() as s:
                with pytest.raises(AppError) as exc:
                    await _run_service(s).cancel_run(owner_id=uid, run_id=ids[key])
                assert exc.value.status_code == 409
                assert exc.value.code == "invalid_cancellation_state"
            async with manager.session_factory() as s:
                row = await s.get(EvaluationRun, ids[key])
                assert row is not None and row.cancel_requested_at is None

        # 5. Simulated race: session A cached 'running'; worker commits 'succeeded' first.
        async with (
            manager.session_factory() as api_s,
            manager.session_factory() as worker_s,
        ):
            cached = await api_s.get(EvaluationRun, ids["race_done"])
            assert cached is not None and cached.status == "running"
            w_row = await worker_s.get(EvaluationRun, ids["race_done"])
            assert w_row is not None
            w_row.status = "succeeded"
            w_row.completed_at = datetime.now(UTC)
            await worker_s.commit()

            with pytest.raises(AppError) as exc:
                await _run_service(api_s).cancel_run(owner_id=uid, run_id=ids["race_done"])
            assert exc.value.status_code == 409
            assert exc.value.code == "invalid_cancellation_state"

        async with manager.session_factory() as s:
            final = await s.get(EvaluationRun, ids["race_done"])
            assert final is not None
            assert final.status == "succeeded"
            assert final.cancel_requested_at is None

        # 6. Simulated race: session A cached 'queued'; worker transitions to 'running' first.
        async with (
            manager.session_factory() as api_s,
            manager.session_factory() as worker_s,
        ):
            cached_q = await api_s.get(EvaluationRun, ids["race_start"])
            assert cached_q is not None and cached_q.status == "queued"
            w_q = await worker_s.get(EvaluationRun, ids["race_start"])
            assert w_q is not None
            w_q.status = "running"
            await worker_s.commit()

            res = await _run_service(api_s).cancel_run(owner_id=uid, run_id=ids["race_start"])
            assert res.status == "running"
            assert res.cancel_requested_at is not None
    finally:
        await manager.dispose()


@pytest.mark.asyncio
async def test_f02_partial_terminal_failure_recomputes_metrics_idempotently(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "f02_partial.db"
    settings = _make_settings(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    manager = DatabaseManager(settings)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    policy = RetryPolicyConfig(lease_duration_seconds=30.0, max_attempts=1)
    try:
        async with manager.session_factory() as s:
            u = User(email="f02@example.com", hashed_password="x", is_active=True)
            s.add(u)
            await s.flush()

            # Scenario A: 5 total, 2 passed, 1 failed, 2 unfinished.
            r_partial = EvaluationRun(
                owner_id=u.id,
                target_type="agent",
                target_id=uuid4(),
                config_snapshot_json={},
                data_snapshot_json={"cases": []},
                snapshot_meta_json={},
                config_hash="1" * 64,
                data_hash="2" * 64,
                status="running",
                total_cases=5,
            )
            # Scenario B: 0 persisted results.
            r_empty = EvaluationRun(
                owner_id=u.id,
                target_type="agent",
                target_id=uuid4(),
                config_snapshot_json={},
                data_snapshot_json={"cases": []},
                snapshot_meta_json={},
                config_hash="3" * 64,
                data_hash="4" * 64,
                status="running",
                total_cases=3,
            )
            # Scenario D: 1 passed, 1 error, 1 unfinished; plus all-error (2 total, 2 error).
            r_err_mix = EvaluationRun(
                owner_id=u.id,
                target_type="agent",
                target_id=uuid4(),
                config_snapshot_json={},
                data_snapshot_json={"cases": []},
                snapshot_meta_json={},
                config_hash="5" * 64,
                data_hash="6" * 64,
                status="running",
                total_cases=3,
            )
            r_all_err = EvaluationRun(
                owner_id=u.id,
                target_type="agent",
                target_id=uuid4(),
                config_snapshot_json={},
                data_snapshot_json={"cases": []},
                snapshot_meta_json={},
                config_hash="7" * 64,
                data_hash="8" * 64,
                status="running",
                total_cases=2,
            )
            s.add_all([r_partial, r_empty, r_err_mix, r_all_err])
            await s.flush()

            s.add_all(
                [
                    EvaluationCaseResult(
                        run_id=r_partial.id,
                        owner_id=u.id,
                        case_key="c1",
                        status="passed",
                        input_message="q1",
                        overall_score=1.0,
                        passed=True,
                        duration_ms=100,
                    ),
                    EvaluationCaseResult(
                        run_id=r_partial.id,
                        owner_id=u.id,
                        case_key="c2",
                        status="passed",
                        input_message="q2",
                        overall_score=0.9,
                        passed=True,
                        duration_ms=200,
                    ),
                    EvaluationCaseResult(
                        run_id=r_partial.id,
                        owner_id=u.id,
                        case_key="c3",
                        status="failed",
                        input_message="q3",
                        overall_score=0.2,
                        passed=False,
                        duration_ms=300,
                    ),
                    EvaluationCaseResult(
                        run_id=r_err_mix.id,
                        owner_id=u.id,
                        case_key="e1",
                        status="passed",
                        input_message="q1",
                        overall_score=1.0,
                        passed=True,
                    ),
                    EvaluationCaseResult(
                        run_id=r_err_mix.id,
                        owner_id=u.id,
                        case_key="e2",
                        status="error",
                        input_message="q2",
                        error_code="timeout",
                    ),
                    EvaluationCaseResult(
                        run_id=r_all_err.id,
                        owner_id=u.id,
                        case_key="a1",
                        status="error",
                        input_message="q1",
                    ),
                    EvaluationCaseResult(
                        run_id=r_all_err.id,
                        owner_id=u.id,
                        case_key="a2",
                        status="error",
                        input_message="q2",
                    ),
                ]
            )
            j_partial = EvaluationJob(
                run_id=r_partial.id,
                owner_id=u.id,
                status="running",
                worker_id="w1",
                attempt_count=1,
                max_attempts=1,
            )
            j_empty = EvaluationJob(
                run_id=r_empty.id,
                owner_id=u.id,
                status="running",
                worker_id="w1",
                attempt_count=1,
                max_attempts=1,
            )
            j_mix = EvaluationJob(
                run_id=r_err_mix.id,
                owner_id=u.id,
                status="running",
                worker_id="w1",
                attempt_count=1,
                max_attempts=1,
            )
            j_all_err = EvaluationJob(
                run_id=r_all_err.id,
                owner_id=u.id,
                status="running",
                worker_id="w1",
                attempt_count=1,
                max_attempts=1,
            )
            s.add_all([j_partial, j_empty, j_mix, j_all_err])
            await s.commit()
            p_id, e_id, m_id, ae_id = r_partial.id, r_empty.id, r_err_mix.id, r_all_err.id
            jp_id, je_id, jm_id, jae_id = j_partial.id, j_empty.id, j_mix.id, j_all_err.id

        # Exhaust retries on all four jobs.
        async with manager.session_factory() as s:
            q = EvaluationJobQueue(s, policy=policy)
            for jid in (jp_id, je_id, jm_id, jae_id):
                await q.fail_or_retry_job(
                    job_id=jid,
                    worker_id="w1",
                    error_code="eval_worker_error",
                    error_message="boom",
                )

        async with manager.session_factory() as s:
            # Scenario A assertions.
            rp = await s.get(EvaluationRun, p_id)
            assert rp is not None
            assert rp.status == "partial"
            assert rp.total_cases == 5
            assert rp.completed_cases == 3
            assert rp.passed_cases == 2
            assert rp.failed_cases == 1
            assert rp.error_cases == 0
            assert rp.summary_metrics_json is not None
            assert rp.summary_metrics_json["passed_cases"] == 2
            assert rp.summary_metrics_json["failed_cases"] == 1
            assert rp.summary_metrics_json["error_cases"] == 0
            assert rp.summary_metrics_json["pass_rate"] == round(2 / 3, 4)
            snap_before = dict(rp.summary_metrics_json)
            completed_before = rp.completed_at

            # Scenario C: repeated sync is idempotent.
            q = EvaluationJobQueue(s, policy=policy)
            await q._sync_run_terminal_failure(
                run_id=p_id,
                error_code="other_error",
                error_message="should be ignored",
                now=datetime.now(UTC) + timedelta(minutes=5),
            )
            await s.commit()
            rp2 = await s.get(EvaluationRun, p_id)
            assert rp2 is not None
            assert rp2.status == "partial"
            assert rp2.error_code == "eval_worker_error"
            assert rp2.completed_at == completed_before
            assert rp2.summary_metrics_json == snap_before

            # Scenario B assertions.
            re_run = await s.get(EvaluationRun, e_id)
            assert re_run is not None
            assert re_run.status == "failed"
            assert re_run.completed_cases == 0
            assert re_run.passed_cases == 0
            assert re_run.failed_cases == 0
            assert re_run.error_cases == 0
            assert re_run.summary_metrics_json is not None
            assert re_run.summary_metrics_json["total_cases"] == 0

            # Scenario D assertions.
            rm = await s.get(EvaluationRun, m_id)
            assert rm is not None
            assert rm.status == "partial"
            assert rm.completed_cases == 2
            assert rm.passed_cases == 1
            assert rm.failed_cases == 0
            assert rm.error_cases == 1

            rae = await s.get(EvaluationRun, ae_id)
            assert rae is not None
            assert rae.status == "failed"
            assert rae.completed_cases == 2
            assert rae.error_cases == 2
    finally:
        await manager.dispose()


@pytest.mark.asyncio
async def test_f03_retryable_result_replacement_across_early_returns(tmp_path: Path) -> None:
    from app.models import Agent

    db_file = tmp_path / "f03_retry.db"
    settings = _make_settings(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    manager = DatabaseManager(settings)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    provider = _StubProvider(reply="Paris")

    def _exec_factory(session):
        agent_svc = AgentService(session=session)
        reg = create_default_registry()
        return AgentExecutionService(
            session=session,
            agent_service=agent_svc,
            providers={"ollama": provider},
            tool_binding_service=ToolBindingService(
                session=session, agent_service=agent_svc, registry=reg
            ),
            tool_registry=reg,
            tool_executor=ToolExecutor(reg),
        )

    runner = EvaluationRunner(
        session_factory=manager.session_factory,
        agent_exec_service_factory=_exec_factory,
        providers={"ollama": provider},
        limits=EvaluationRunLimits(case_timeout_seconds=5.0),
    )

    try:
        async with manager.session_factory() as s:
            u = User(email="f03@example.com", hashed_password="x", is_active=True)
            s.add(u)
            await s.flush()
            agent = Agent(
                owner_id=u.id,
                name="A",
                system_prompt="Concise.",
                provider="ollama",
                model_name="phi3:mini",
                temperature=0.0,
                max_tokens=64,
                is_active=True,
            )
            s.add(agent)
            await s.flush()
            uid, aid = u.id, agent.id

            # 1) error -> pre-execution cancelled early return (no IntegrityError).
            r1 = EvaluationRun(
                owner_id=uid,
                target_type="agent",
                target_id=aid,
                config_snapshot_json={"target": {"model_name": "phi3:mini"}, "suite": {}},
                data_snapshot_json={"cases": [{"case_key": "c1", "input_message": "hi"}]},
                snapshot_meta_json={},
                config_hash="1" * 64,
                data_hash="2" * 64,
                status="running",
                cancel_requested_at=datetime.now(UTC),
            )
            s.add(r1)
            await s.flush()
            s.add(
                EvaluationCaseResult(
                    run_id=r1.id,
                    owner_id=uid,
                    case_key="c1",
                    status="error",
                    input_message="hi",
                    error_code="prior_error",
                )
            )
            # 2) cancelled -> retried -> passed.
            r2 = EvaluationRun(
                owner_id=uid,
                target_type="agent",
                target_id=aid,
                config_snapshot_json={
                    "target": {"model_name": "phi3:mini"},
                    "suite": {
                        "evaluators": [{"evaluator_type": "contains", "weight": 1.0}],
                        "thresholds": {"min_case_score": 0.5},
                    },
                },
                data_snapshot_json={
                    "cases": [
                        {"case_key": "c1", "input_message": "cap?", "expected_output": "Paris"}
                    ]
                },
                snapshot_meta_json={},
                config_hash="3" * 64,
                data_hash="4" * 64,
                status="queued",
            )
            s.add(r2)
            await s.flush()
            s.add(
                EvaluationCaseResult(
                    run_id=r2.id,
                    owner_id=uid,
                    case_key="c1",
                    status="cancelled",
                    input_message="cap?",
                    error_code="run_cancelled",
                )
            )
            # 3) error -> unsupported workflow early return (no IntegrityError).
            r3 = EvaluationRun(
                owner_id=uid,
                target_type="workflow",
                target_id=uuid4(),
                config_snapshot_json={"target": {}, "suite": {}},
                data_snapshot_json={"cases": [{"case_key": "c1", "input_message": "wf"}]},
                snapshot_meta_json={},
                config_hash="5" * 64,
                data_hash="6" * 64,
                status="queued",
            )
            s.add(r3)
            await s.flush()
            s.add(
                EvaluationCaseResult(
                    run_id=r3.id,
                    owner_id=uid,
                    case_key="c1",
                    status="error",
                    input_message="wf",
                    error_code="prior_error",
                )
            )
            await s.commit()
            r1_id, r2_id, r3_id = r1.id, r2.id, r3.id

        # Case 1: invoke _execute_single_case directly to hit pre-execution cancel branch.
        await runner._execute_single_case(
            run_id=r1_id,
            owner_id=uid,
            target_type="agent",
            target_id=aid,
            case={"case_key": "c1", "input_message": "hi"},
            suite_cfg={},
            target_model_name="phi3:mini",
        )
        # Case 2: cancelled row replaced cleanly by passed row via execute_run().
        out2 = await runner.execute_run(run_id=r2_id)
        assert out2.status == "succeeded"
        # Case 3: error row replaced cleanly by workflow_eval_unsupported row.
        out3 = await runner.execute_run(run_id=r3_id)
        assert out3.status == "failed"

        # Case 4: finalized 'passed' row MUST be protected from accidental overwrite.
        wrote = await runner._persist_case_result(
            result=EvaluationCaseResult(
                run_id=r2_id,
                owner_id=uid,
                case_key="c1",
                status="error",
                input_message="cap?",
                error_code="overwrite_attempt",
            )
        )
        assert wrote is False

        # Verify single row per (run_id, case_key) and exact final statuses.
        async with manager.session_factory() as s:
            r1_rows = (
                (
                    await s.execute(
                        select(EvaluationCaseResult).where(EvaluationCaseResult.run_id == r1_id)
                    )
                )
                .scalars()
                .all()
            )
            assert len(r1_rows) == 1
            assert r1_rows[0].status == "cancelled"
            assert r1_rows[0].error_code == "run_cancelled"

            r2_rows = (
                (
                    await s.execute(
                        select(EvaluationCaseResult).where(EvaluationCaseResult.run_id == r2_id)
                    )
                )
                .scalars()
                .all()
            )
            assert len(r2_rows) == 1
            assert r2_rows[0].status == "passed"

            r3_rows = (
                (
                    await s.execute(
                        select(EvaluationCaseResult).where(EvaluationCaseResult.run_id == r3_id)
                    )
                )
                .scalars()
                .all()
            )
            assert len(r3_rows) == 1
            assert r3_rows[0].status == "error"
            assert r3_rows[0].error_code == "workflow_eval_unsupported"
    finally:
        await manager.dispose()


def test_s11_f04_f06_strict_judge_json_and_max_tokens() -> None:
    from app.evaluations.evaluators.llm_judge import parse_judge_json

    with pytest.raises(ValidationError):
        EvaluationSuiteCreate(
            name="Too small",
            evaluators=[EvaluatorConfig(evaluator_type="llm_judge")],
            judge_provider="ollama",
            judge_model="phi3:mini",
            judge_max_tokens=16,
        )
    with pytest.raises(ValidationError):
        EvaluationSuiteCreate(
            name="Too large",
            evaluators=[EvaluatorConfig(evaluator_type="llm_judge")],
            judge_provider="ollama",
            judge_model="phi3:mini",
            judge_max_tokens=8000,
        )
    with pytest.raises(ValueError, match="not boolean"):
        parse_judge_json('{"score": true, "passed": true, "reasoning": "ok", "evidence": []}')
    with pytest.raises(ValueError, match="list of strings"):
        parse_judge_json('{"score": 1.0, "passed": true, "reasoning": "ok", "evidence": [123]}')
    with pytest.raises(ValueError, match="must be a string"):
        parse_judge_json('{"score": 1.0, "passed": true, "reasoning": 42, "evidence": []}')


@pytest.mark.asyncio
async def test_s11_f05_f06_f07_observability_and_error_isolation(tmp_path: Path) -> None:
    from app.evaluations.evaluators.registry import create_default_evaluator_registry
    from app.models import Agent
    from app.services.operations_service import OperationsService
    from app.workflows.queue import WorkflowJobQueue

    db_file = tmp_path / "s11_reliability.db"
    settings = _make_settings(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    manager = DatabaseManager(settings)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    provider = _StubProvider(reply="Paris")
    app = create_app(settings=settings, providers={"ollama": provider})
    await app.state.db.dispose()
    app.state.db = manager

    try:
        # F-06: invalid status query returns 422; self-comparison returns 400.
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            hdr = await _auth_header(client, "s11@example.com")
            bad_runs = await client.get("/api/v1/evaluations/runs?status=bogus", headers=hdr)
            assert bad_runs.status_code == 422

            dummy_id = str(uuid4())
            bad_cmp = await client.post(
                "/api/v1/evaluations/compare",
                headers=hdr,
                json={"baseline_run_id": dummy_id, "candidate_run_id": dummy_id},
            )
            assert bad_cmp.status_code == 400
            assert bad_cmp.json()["error"]["code"] == "self_comparison_not_allowed"

        # F-05: fail_or_retry_job cancels instead of retrying when parent run is cancelled.
        async with manager.session_factory() as s:
            u = User(email="s11-cancel@example.com", hashed_password="x", is_active=True)
            s.add(u)
            await s.flush()
            agent = Agent(
                owner_id=u.id,
                name="S11 Agent",
                system_prompt="Brief.",
                provider="ollama",
                model_name="phi3:mini",
                temperature=0.0,
                max_tokens=64,
                is_active=True,
            )
            s.add(agent)
            await s.flush()
            run_cx = EvaluationRun(
                owner_id=u.id,
                target_type="agent",
                target_id=agent.id,
                config_snapshot_json={},
                data_snapshot_json={"cases": []},
                snapshot_meta_json={},
                config_hash="a" * 64,
                data_hash="b" * 64,
                status="running",
                cancel_requested_at=datetime.now(UTC),
            )
            s.add(run_cx)
            await s.flush()
            j_cx = EvaluationJob(
                run_id=run_cx.id,
                owner_id=u.id,
                status="running",
                worker_id="w-cx",
                attempt_count=1,
                max_attempts=3,
            )
            s.add(j_cx)
            await s.commit()
            u_id, a_id, j_cx_id = u.id, agent.id, j_cx.id

        async with manager.session_factory() as s:
            q = EvaluationJobQueue(
                s, policy=RetryPolicyConfig(lease_duration_seconds=30.0, max_attempts=3)
            )
            requeued, _, _ = await q.fail_or_retry_job(
                job_id=j_cx_id,
                worker_id="w-cx",
                error_code="worker_shutdown_cancelled",
                error_message="shutdown",
            )
            assert requeued is False
            j_after = await s.get(EvaluationJob, j_cx_id)
            assert j_after is not None and j_after.status == "cancelled"

        # F-07: unexpected evaluator exception isolates cleanly per case.
        class _BoomEvaluator:
            evaluator_type = "boom_eval"
            version = "1.0.0"
            description = "boom"
            deterministic = True

            def config_schema(self):
                return {}

            def evaluate(self, _data, _config, *, name=None):
                raise RuntimeError("boom inside evaluator")

        reg = create_default_evaluator_registry()
        reg.register(_BoomEvaluator())

        def _exec_factory(session):
            agent_svc = AgentService(session=session)
            treg = create_default_registry()
            return AgentExecutionService(
                session=session,
                agent_service=agent_svc,
                providers={"ollama": provider},
                tool_binding_service=ToolBindingService(
                    session=session, agent_service=agent_svc, registry=treg
                ),
                tool_registry=treg,
                tool_executor=ToolExecutor(treg),
            )

        async with manager.session_factory() as s:
            r_boom = EvaluationRun(
                owner_id=u_id,
                target_type="agent",
                target_id=a_id,
                config_snapshot_json={
                    "target": {"model_name": "phi3:mini"},
                    "suite": {
                        "evaluators": [
                            {"evaluator_type": "boom_eval", "weight": 1.0},
                            {"evaluator_type": "contains", "weight": 1.0},
                        ],
                        "thresholds": {"min_case_score": 0.5},
                    },
                },
                data_snapshot_json={
                    "cases": [
                        {"case_key": "c1", "input_message": "cap?", "expected_output": "Paris"}
                    ]
                },
                snapshot_meta_json={},
                config_hash="c" * 64,
                data_hash="d" * 64,
                status="queued",
            )
            s.add(r_boom)
            await s.commit()
            r_boom_id = r_boom.id

        runner = EvaluationRunner(
            session_factory=manager.session_factory,
            agent_exec_service_factory=_exec_factory,
            providers={"ollama": provider},
            evaluator_registry=reg,
            limits=EvaluationRunLimits(case_timeout_seconds=5.0),
        )
        out = await runner.execute_run(run_id=r_boom_id)
        assert out.status == "succeeded"
        async with manager.session_factory() as s:
            row = (
                await s.execute(
                    select(EvaluationCaseResult).where(EvaluationCaseResult.run_id == r_boom_id)
                )
            ).scalar_one()
            assert row.evaluator_results_json is not None
            boom_res = next(
                e for e in row.evaluator_results_json if e["evaluator_type"] == "boom_eval"
            )
            assert boom_res["status"] == "error"
            assert boom_res["error_code"] == "evaluator_runtime_error"

            # Phase 3: Metrics snapshot includes process_local label & DB-backed evaluation_db.
            ops = OperationsService(session=s, db_manager=manager, metrics=MetricsRegistry())
            snap = await ops.build_metrics_snapshot()
            assert snap["metrics_scope"] == "process_local"
            assert snap["evaluation_db"]["runs_total"] >= 2
            prom = MetricsRegistry()
            prom.observe_provider_call(provider="ollama", duration_ms=12.5)
            assert 'agentflow_provider_latency_ms_avg{provider="ollama"} 12.5' in (
                prom.render_prometheus()
            )

        # Phase 2: WorkflowJobQueue expired lease recovery SQLite conditional path.
        async with manager.session_factory() as s:
            from app.models import Workflow, WorkflowExecution, WorkflowExecutionJob

            wf = Workflow(owner_id=u_id, name="WF Rec", is_active=True)
            s.add(wf)
            await s.flush()
            ex = WorkflowExecution(
                workflow_id=wf.id,
                owner_id=u_id,
                status="running",
                input_json={"message": "hi"},
                total_nodes=1,
                completed_nodes=0,
            )
            s.add(ex)
            await s.flush()
            wf_job = WorkflowExecutionJob(
                workflow_execution_id=ex.id,
                owner_id=u_id,
                job_type="start",
                status="running",
                worker_id="dead-wf-worker",
                attempt_count=1,
                max_attempts=3,
                lease_expires_at=datetime.now(UTC) - timedelta(seconds=10),
            )
            s.add(wf_job)
            await s.commit()
            wf_job_id = wf_job.id

        async with manager.session_factory() as s:
            wq = WorkflowJobQueue(
                s, policy=RetryPolicyConfig(lease_duration_seconds=30.0, max_attempts=3)
            )
            requeued_wf, failed_wf = await wq.recover_expired_leases()
            assert (requeued_wf, failed_wf) == (1, 0)
            refreshed_wf = await s.get(WorkflowExecutionJob, wf_job_id)
            assert refreshed_wf is not None and refreshed_wf.status == "queued"
    finally:
        await manager.dispose()
