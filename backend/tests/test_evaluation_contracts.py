"""Unit tests for Sprint 10 Phase 1: eval settings, schemas, snapshots, models, and FKs."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.core.config import Settings
from app.core.security import hash_password
from app.db.session import REQUIRED_TABLES, DatabaseManager
from app.evaluations import (
    EvaluationCaseCreate,
    EvaluationCaseUpdate,
    EvaluationDatasetCreate,
    EvaluationDatasetUpdate,
    EvaluationRunCreate,
    EvaluationSuiteCreate,
    EvaluatorConfig,
    build_agent_snapshot_bundle,
    build_data_snapshot,
    build_workflow_snapshot_bundle,
    canonical_json_sha256,
)
from app.evaluations.snapshot import (
    build_kb_reference_snapshots,
    build_memory_reference_snapshots,
)
from app.models import (
    Base,
    EvaluationCase,
    EvaluationCaseResult,
    EvaluationDataset,
    EvaluationJob,
    EvaluationRun,
    EvaluationSuite,
    User,
)
from app.tools.registry import create_default_registry

TEST_JWT_SECRET = "test-only-jwt-secret-key-minimum-32-chars!"


def _make_settings(db_url: str, **overrides) -> Settings:
    return Settings(
        app_name="AgentFlow API",
        app_version="0.10.0",
        environment="test",
        database_url=db_url,
        jwt_secret_key=TEST_JWT_SECRET,
        **overrides,
    )


def _enable_sqlite_fks(manager: DatabaseManager) -> None:
    @event.listens_for(manager.engine.sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


# ---------------------------------------------------------------------------
# Settings validation
# ---------------------------------------------------------------------------


def test_eval_settings_defaults_and_bounds() -> None:
    s = _make_settings("sqlite+aiosqlite:///:memory:")
    assert s.eval_max_cases_per_run == 100
    assert s.eval_case_concurrency == 1
    assert s.eval_case_timeout_seconds == 120.0
    assert s.eval_run_timeout_seconds == 1800.0
    assert s.eval_judge_max_retries == 1
    assert s.eval_max_input_bytes == 16384
    assert s.eval_max_output_bytes == 32768

    # Valid and invalid boundary values for eval_max_cases_per_run (1..100).
    assert (
        _make_settings(
            "sqlite+aiosqlite:///:memory:", eval_max_cases_per_run=1
        ).eval_max_cases_per_run
        == 1
    )
    assert (
        _make_settings(
            "sqlite+aiosqlite:///:memory:", eval_max_cases_per_run=100
        ).eval_max_cases_per_run
        == 100
    )
    with pytest.raises(ValidationError):
        _make_settings("sqlite+aiosqlite:///:memory:", eval_max_cases_per_run=0)
    with pytest.raises(ValidationError):
        _make_settings("sqlite+aiosqlite:///:memory:", eval_max_cases_per_run=101)

    # Rejects concurrency > 8, judge retries > 1, run timeout < case timeout.
    with pytest.raises(ValidationError):
        _make_settings("sqlite+aiosqlite:///:memory:", eval_case_concurrency=9)
    with pytest.raises(ValidationError):
        _make_settings("sqlite+aiosqlite:///:memory:", eval_judge_max_retries=2)
    with pytest.raises(ValidationError):
        _make_settings(
            "sqlite+aiosqlite:///:memory:",
            eval_case_timeout_seconds=120.0,
            eval_run_timeout_seconds=60.0,
        )


def test_required_tables_includes_all_eval_tables() -> None:
    expected = {
        "evaluation_datasets",
        "evaluation_cases",
        "evaluation_suites",
        "evaluation_runs",
        "evaluation_case_results",
        "evaluation_jobs",
    }
    assert expected.issubset(set(REQUIRED_TABLES))


# ---------------------------------------------------------------------------
# Strict Pydantic schema validation
# ---------------------------------------------------------------------------


def test_schemas_forbid_extra_fields_and_code_execution_keys() -> None:
    with pytest.raises(ValidationError):
        EvaluatorConfig(evaluator_type="exact_match", unexpected_field=True)  # type: ignore[call-arg]

    with pytest.raises(ValidationError, match="forbidden key"):
        EvaluatorConfig(
            evaluator_type="exact_match",
            config={"python_code": "import os"},
        )

    with pytest.raises(ValidationError, match="forbidden key"):
        EvaluatorConfig(
            evaluator_type="exact_match",
            config={"nested": {"import_path": "evil.module"}},
        )

    # Deeply nested forbidden keys inside lists and tuples must also be rejected.
    with pytest.raises(ValidationError, match="forbidden key"):
        EvaluatorConfig(
            evaluator_type="exact_match",
            config={"items": [{"nested": [{"PYTHON_CODE": "bad"}]}]},
        )

    with pytest.raises(ValidationError, match="forbidden key"):
        EvaluatorConfig(
            evaluator_type="exact_match",
            config={"items": ({"exec": "print(1)"},)},
        )

    # Non-finite floats (NaN, +Inf, -Inf) rejected at top level and nested.
    for bad_float in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValidationError, match="non-finite"):
            EvaluatorConfig(evaluator_type="exact_match", config={"threshold": bad_float})
        with pytest.raises(ValidationError, match="non-finite"):
            EvaluatorConfig(
                evaluator_type="exact_match",
                config={"nested": [{"limits": [bad_float]}]},
            )
        with pytest.raises(ValueError):
            canonical_json_sha256({"bad": bad_float})

    with pytest.raises(ValidationError):
        EvaluatorConfig(evaluator_type="arbitrary_python")  # type: ignore[arg-type]


def test_case_dataset_suite_and_run_validation() -> None:
    # Reject invalid case key & oversized input/output.
    with pytest.raises(ValidationError):
        EvaluationCaseCreate(case_key="bad key!", input_message="hi")
    with pytest.raises(ValidationError, match="16384 bytes"):
        EvaluationCaseCreate(case_key="big_in", input_message="a" * 16385)
    with pytest.raises(ValidationError, match="32768 bytes"):
        EvaluationCaseCreate(
            case_key="big_out",
            input_message="hi",
            expected_output="b" * 32769,
        )

    # Duplicate case keys rejected inside dataset create.
    with pytest.raises(ValidationError, match="Duplicate case_key"):
        EvaluationDatasetCreate(
            name="Dup DS",
            cases=[
                EvaluationCaseCreate(case_key="c1", input_message="one"),
                EvaluationCaseCreate(case_key="c1", input_message="two"),
            ],
        )

    # Tag normalization deduplicates & lowercases on both create and update.
    ds = EvaluationDatasetCreate(name="Math DS", tags=["Math", "math", "  Tooling "])
    assert ds.tags == ["math", "tooling"]
    ds_upd = EvaluationDatasetUpdate(tags=["Math", "math", "  ", "  RAG "])
    assert ds_upd.tags == ["math", "rag"]
    assert EvaluationDatasetUpdate(tags=["   ", ""]).tags is None

    # EvaluationCaseUpdate reuses expected_tools and forbidden-key/non-finite validators.
    assert EvaluationCaseUpdate(expected_tools=["   ", ""]).expected_tools is None
    assert EvaluationCaseUpdate(expected_tools=[" calc ", "calc"]).expected_tools == [
        "calc",
        "calc",
    ]
    with pytest.raises(ValidationError, match="forbidden key"):
        EvaluationCaseUpdate(expected_tool_args={"items": [{"python_code": "1"}]})
    with pytest.raises(ValidationError, match="forbidden key"):
        EvaluationCaseUpdate(metadata_json={"eval": "1+1"})
    with pytest.raises(ValidationError, match="non-finite"):
        EvaluationCaseUpdate(metadata_json={"score": float("inf")})

    # Suite pairing rules.
    with pytest.raises(ValidationError, match="both be set or both be omitted"):
        EvaluationSuiteCreate(
            name="Bad Judge",
            evaluators=[EvaluatorConfig(evaluator_type="exact_match")],
            judge_provider="ollama",
        )
    with pytest.raises(ValidationError, match="requires judge_provider"):
        EvaluationSuiteCreate(
            name="Missing Judge",
            evaluators=[EvaluatorConfig(evaluator_type="llm_judge")],
        )
    with pytest.raises(ValidationError, match="judge_provider must be one of"):
        EvaluationSuiteCreate(
            name="Unsupported Provider",
            evaluators=[EvaluatorConfig(evaluator_type="exact_match")],
            judge_provider="openai",
            judge_model="gpt-4o",
        )

    ok_suite = EvaluationSuiteCreate(
        name="Det + Judge",
        evaluators=[
            EvaluatorConfig(evaluator_type="exact_match"),
            EvaluatorConfig(evaluator_type="llm_judge", weight=2.0),
        ],
        judge_provider="ollama",
        judge_model="phi3:mini",
        judge_temperature=0.0,
        judge_max_tokens=512,
    )
    assert ok_suite.judge_provider == "ollama"

    # Run create rejects extra keys, short keys, whitespace, and control characters.
    ok_run = EvaluationRunCreate(
        target_type="agent",
        target_id=uuid4(),
        dataset_id=uuid4(),
        suite_id=uuid4(),
        idempotency_key="eval-run_2026:abc.1",
    )
    assert ok_run.idempotency_key == "eval-run_2026:abc.1"

    for bad_key in (
        "short",
        "bad\nkey\r\n12345",
        "has spaces 1234",
        "trailing\n12345",
        "key12345\n",
    ):
        with pytest.raises(ValidationError):
            EvaluationRunCreate(
                target_type="agent",
                target_id=uuid4(),
                dataset_id=uuid4(),
                suite_id=uuid4(),
                idempotency_key=bad_key,
            )


# ---------------------------------------------------------------------------
# Snapshot separation, determinism & immutability
# ---------------------------------------------------------------------------


def test_agent_and_workflow_snapshots_are_separated_and_immutable() -> None:
    registry = create_default_registry()
    tools = registry.list_definitions()
    now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)

    raw_cases = [
        {
            "case_id": uuid4(),
            "case_key": "calc_1",
            "category": "math",
            "sequence_number": 1,
            "input_message": "What is 6 * 7?",
            "expected_output": "42",
            "expected_tools": ["calculator"],
            "metadata_json": {"tags": ["easy"]},
        }
    ]
    data_snap = build_data_snapshot(
        dataset_id=str(uuid4()),
        dataset_name="Math Bench",
        dataset_version=2,
        target_type="agent",
        cases=raw_cases,
    )
    # Mutating caller input after snapshot creation must not affect data_snap.
    raw_cases[0]["metadata_json"]["tags"].append("mutated")
    assert data_snap["cases"][0]["metadata_json"]["tags"] == ["easy"]

    agent_cfg = {
        "agent_id": uuid4(),
        "name": "Solver",
        "system_prompt": "Solve carefully.",
        "provider": "ollama",
        "model_name": "phi3:mini",
        "temperature": 0.0,
        "max_tokens": 512,
        "updated_at": now,
    }
    suite_cfg = {
        "suite_id": uuid4(),
        "name": "Core Suite",
        "version": 1,
        "evaluators": [{"evaluator_type": "exact_match", "weight": 1.0}],
        "thresholds": {"min_case_score": 0.5},
        "judge_provider": None,
        "judge_model": None,
    }
    limits = {"max_rounds": 5, "max_calls": 10, "case_timeout_seconds": 120.0}

    bundle_frozen = build_agent_snapshot_bundle(
        agent=agent_cfg,
        tools=tools,
        suite=suite_cfg,
        data_snapshot=data_snap,
        execution_limits=limits,
        captured_at=now,
    )
    assert bundle_frozen.snapshot_meta.reproducibility_level == "config_and_data_frozen"
    assert bundle_frozen.snapshot_meta.mutable_dependencies == ()
    assert len(bundle_frozen.config_snapshot["tools"]) == 2
    assert bundle_frozen.config_snapshot["tools"][0]["implementation_version"] == "builtin:v1"
    assert len(bundle_frozen.config_snapshot["tools"][0]["schema_sha256"]) == 64

    # Deep immutability: nested mappings, sequences, and metadata cannot be mutated.
    with pytest.raises(TypeError):
        bundle_frozen.config_snapshot["target"]["system_prompt"] = "MUTATED"
    with pytest.raises(AttributeError):
        bundle_frozen.config_snapshot["tools"].append({})  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        bundle_frozen.data_snapshot["cases"][0]["input_message"] = "MUTATED"
    with pytest.raises(ValidationError):
        bundle_frozen.snapshot_meta.config_hash = "0" * 64  # type: ignore[misc]
    with pytest.raises(AttributeError):
        bundle_frozen.snapshot_meta.limitations.append("tamper")  # type: ignore[attr-defined]

    # Serialization returns pure JSON-compatible dict/list structures matching original hash.
    dumped = bundle_frozen.model_dump(mode="json")
    assert isinstance(dumped["config_snapshot"], dict)
    assert isinstance(dumped["config_snapshot"]["tools"], list)
    assert isinstance(dumped["snapshot_meta"]["mutable_dependencies"], list)
    assert (
        canonical_json_sha256(dumped["config_snapshot"]) == bundle_frozen.snapshot_meta.config_hash
    )
    plain_cfg, plain_data = bundle_frozen.to_plain_dicts()
    plain_cfg["target"]["system_prompt"] = "LOCAL_COPY_ONLY"
    assert bundle_frozen.config_snapshot["target"]["system_prompt"] == "Solve carefully."
    assert canonical_json_sha256(plain_data) == bundle_frozen.snapshot_meta.data_hash

    # Mutate input structures after building; bundle must remain unchanged.
    agent_cfg["system_prompt"] = "TAMPERED"
    suite_cfg["evaluators"].append({"evaluator_type": "contains"})
    limits["max_rounds"] = 999
    assert bundle_frozen.config_snapshot["target"]["system_prompt"] == "Solve carefully."
    assert len(bundle_frozen.config_snapshot["suite"]["evaluators"]) == 1
    assert bundle_frozen.config_snapshot["execution_limits"]["max_rounds"] == 5

    # Adding mutable KB/memory references downgrades reproducibility claim honestly.
    bundle_mutable = build_agent_snapshot_bundle(
        agent={**agent_cfg, "system_prompt": "Solve carefully."},
        tools=tools,
        suite={
            **suite_cfg,
            "evaluators": [{"evaluator_type": "exact_match", "weight": 1.0}],
        },
        data_snapshot=data_snap,
        execution_limits={"max_rounds": 5, "max_calls": 10, "case_timeout_seconds": 120.0},
        kb_refs=[
            {
                "kb_id": uuid4(),
                "name": "Docs",
                "document_checksums": ["b" * 64, "a" * 64],
                "embedding_model": "nomic-embed-text",
                "embedding_dimensions": 768,
            }
        ],
        memory_refs=[
            {
                "memory_id": uuid4(),
                "memory_type": "fact",
                "content": "Prefer metric units.",
                "updated_at": now,
            }
        ],
        captured_at=now,
    )
    assert bundle_mutable.snapshot_meta.reproducibility_level == "reference_backed_mutable"
    assert bundle_mutable.snapshot_meta.mutable_dependencies == (
        "agent_memories",
        "knowledge_bases",
    )
    assert bundle_mutable.config_snapshot["knowledge_bases"][0]["mutable_reference"] is True
    assert bundle_mutable.config_snapshot["memories"][0]["mutable_reference"] is True
    assert any("mutable" in line.lower() for line in bundle_mutable.snapshot_meta.limitations)

    # Identical hashes when rebuilt with same inputs; data_hash unchanged by config changes.
    assert bundle_frozen.snapshot_meta.data_hash == bundle_mutable.snapshot_meta.data_hash
    assert bundle_frozen.snapshot_meta.config_hash != bundle_mutable.snapshot_meta.config_hash
    assert canonical_json_sha256({"a": 1, "b": 2}) == canonical_json_sha256({"b": 2, "a": 1})

    # Workflow snapshot flags approval nodes explicitly.
    wf_bundle = build_workflow_snapshot_bundle(
        workflow={"workflow_id": uuid4(), "name": "Review WF", "updated_at": now},
        nodes=[
            {"node_key": "start", "node_type": "start"},
            {"node_key": "gate", "node_type": "approval", "config": {"display_name": "Approve"}},
            {"node_key": "end", "node_type": "end"},
        ],
        edges=[
            {"source_node_key": "start", "target_node_key": "gate", "priority": 0},
            {"source_node_key": "gate", "target_node_key": "end", "priority": 0},
        ],
        agent_configs={},
        agent_tools={},
        suite=suite_cfg,
        data_snapshot=data_snap,
        execution_limits=limits,
        captured_at=now,
    )
    assert wf_bundle.config_snapshot["target_type"] == "workflow"
    assert any("interrupted_approval" in note for note in wf_bundle.snapshot_meta.limitations)

    # UTC normalization produces identical hashes for equivalent timezone-aware instants.
    t_utc = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    t_ist = t_utc.astimezone(timezone(timedelta(hours=5, minutes=30)))
    b_utc = build_agent_snapshot_bundle(
        agent={**agent_cfg, "system_prompt": "Solve carefully.", "updated_at": t_utc},
        tools=tools,
        suite={**suite_cfg, "evaluators": [{"evaluator_type": "exact_match", "weight": 1.0}]},
        data_snapshot=data_snap,
        execution_limits={"max_rounds": 5, "max_calls": 10, "case_timeout_seconds": 120.0},
        captured_at=now,
    )
    b_ist = build_agent_snapshot_bundle(
        agent={**agent_cfg, "system_prompt": "Solve carefully.", "updated_at": t_ist},
        tools=tools,
        suite={**suite_cfg, "evaluators": [{"evaluator_type": "exact_match", "weight": 1.0}]},
        data_snapshot=data_snap,
        execution_limits={"max_rounds": 5, "max_calls": 10, "case_timeout_seconds": 120.0},
        captured_at=now,
    )
    assert b_utc.snapshot_meta.config_hash == b_ist.snapshot_meta.config_hash

    # Workflow agent node referencing missing agent_id must be rejected.
    with pytest.raises(ValueError, match="missing agent configuration"):
        build_workflow_snapshot_bundle(
            workflow={"workflow_id": uuid4(), "name": "Broken WF"},
            nodes=[{"node_key": "a1", "node_type": "agent", "agent_id": uuid4()}],
            edges=[],
            agent_configs={},
            agent_tools={},
            suite=suite_cfg,
            data_snapshot=data_snap,
            execution_limits=limits,
            captured_at=now,
        )

    # KB document_count mismatch must be rejected.
    with pytest.raises(ValueError, match="does not match document_checksums length"):
        build_kb_reference_snapshots(
            [{"kb_id": "k1", "name": "Docs", "document_count": 3, "document_checksums": ["a" * 64]}]
        )

    # Memory reference without content requires valid 64-char hex content_sha256.
    with pytest.raises(ValueError, match="content_sha256"):
        build_memory_reference_snapshots([{"memory_id": "m1", "memory_type": "fact"}])
    with pytest.raises(ValueError, match="content_sha256"):
        build_memory_reference_snapshots(
            [{"memory_id": "m1", "memory_type": "fact", "content_sha256": "not-a-hash"}]
        )
    ok_mem = build_memory_reference_snapshots(
        [
            {
                "memory_id": "m1",
                "memory_type": "fact",
                "content_sha256": "a" * 64,
                "updated_at": t_ist,
            }
        ]
    )
    assert ok_mem[0]["content_sha256"] == "a" * 64
    assert ok_mem[0]["updated_at"] == t_utc.isoformat()


# ---------------------------------------------------------------------------
# ORM relationships, constraints & cross-owner composite FK checks (SQLite FK ON)
# ---------------------------------------------------------------------------


async def test_eval_models_relationships_and_cross_owner_fk_enforcement(tmp_path: Path) -> None:
    db_file = tmp_path / "eval_models.db"
    manager = DatabaseManager(_make_settings(f"sqlite+aiosqlite:///{db_file.as_posix()}"))
    _enable_sqlite_fks(manager)
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    try:
        async with manager.session_factory() as session:
            alice = User(email="alice@example.com", hashed_password=hash_password("StrongPass123!"))
            bob = User(email="bob@example.com", hashed_password=hash_password("StrongPass123!"))
            session.add_all([alice, bob])
            await session.flush()

            ds_a = EvaluationDataset(owner_id=alice.id, name="Alice DS", target_type="agent")
            suite_a = EvaluationSuite(
                owner_id=alice.id,
                name="Alice Suite",
                evaluators_json=[{"evaluator_type": "exact_match"}],
            )
            session.add_all([ds_a, suite_a])
            await session.flush()

            case_a = EvaluationCase(
                dataset_id=ds_a.id,
                owner_id=alice.id,
                case_key="c1",
                input_message="hello",
                expected_output="world",
                sequence_number=1,
            )
            session.add(case_a)
            await session.flush()

            run_a = EvaluationRun(
                owner_id=alice.id,
                dataset_id=ds_a.id,
                suite_id=suite_a.id,
                target_type="agent",
                target_id=uuid4(),
                config_snapshot_json={"k": "v"},
                data_snapshot_json={"cases": []},
                snapshot_meta_json={"schema_version": "1.0"},
                config_hash="a" * 64,
                data_hash="b" * 64,
                status="queued",
            )
            session.add(run_a)
            await session.flush()

            res_a = EvaluationCaseResult(
                run_id=run_a.id,
                case_id=case_a.id,
                owner_id=alice.id,
                case_key="c1",
                status="passed",
                input_message="hello",
                overall_score=0.9,
                passed=True,
            )
            job_a = EvaluationJob(run_id=run_a.id, owner_id=alice.id, status="queued")
            session.add_all([res_a, job_a])
            await session.commit()

            alice_id, bob_id = alice.id, bob.id
            ds_a_id, suite_a_id, case_a_id, run_a_id = ds_a.id, suite_a.id, case_a.id, run_a.id

        # Cross-owner case -> dataset must fail at DB level.
        with pytest.raises(IntegrityError):
            async with manager.session_factory() as s:
                s.add(
                    EvaluationCase(
                        dataset_id=ds_a_id,
                        owner_id=bob_id,
                        case_key="cross",
                        input_message="hi",
                    )
                )
                await s.commit()

        # Cross-owner run -> dataset must fail at DB level.
        with pytest.raises(IntegrityError):
            async with manager.session_factory() as s:
                s.add(
                    EvaluationRun(
                        owner_id=bob_id,
                        dataset_id=ds_a_id,
                        suite_id=None,
                        target_type="agent",
                        target_id=uuid4(),
                        config_snapshot_json={},
                        data_snapshot_json={},
                        snapshot_meta_json={},
                        config_hash="a" * 64,
                        data_hash="b" * 64,
                    )
                )
                await s.commit()

        # Cross-owner run -> suite must fail at DB level.
        with pytest.raises(IntegrityError):
            async with manager.session_factory() as s:
                s.add(
                    EvaluationRun(
                        owner_id=bob_id,
                        dataset_id=None,
                        suite_id=suite_a_id,
                        target_type="agent",
                        target_id=uuid4(),
                        config_snapshot_json={},
                        data_snapshot_json={},
                        snapshot_meta_json={},
                        config_hash="a" * 64,
                        data_hash="b" * 64,
                    )
                )
                await s.commit()

        # Cross-owner result -> run must fail at DB level.
        with pytest.raises(IntegrityError):
            async with manager.session_factory() as s:
                s.add(
                    EvaluationCaseResult(
                        run_id=run_a_id,
                        case_id=None,
                        owner_id=bob_id,
                        case_key="cross_res",
                        input_message="hi",
                    )
                )
                await s.commit()

        # Cross-owner result -> case must fail at DB level.
        with pytest.raises(IntegrityError):
            async with manager.session_factory() as s:
                s.add(
                    EvaluationCaseResult(
                        run_id=run_a_id,
                        case_id=case_a_id,
                        owner_id=bob_id,
                        case_key="cross_case",
                        input_message="hi",
                    )
                )
                await s.commit()

        # Cross-owner job -> run must fail at DB level.
        with pytest.raises(IntegrityError):
            async with manager.session_factory() as s:
                s.add(EvaluationJob(run_id=run_a_id, owner_id=bob_id, status="queued"))
                await s.commit()

        # Paired judge_provider/judge_model check enforced at DB level.
        with pytest.raises(IntegrityError):
            async with manager.session_factory() as s:
                s.add(
                    EvaluationSuite(
                        owner_id=alice_id,
                        name="Broken Judge",
                        evaluators_json=[],
                        judge_provider="ollama",
                        judge_model=None,
                    )
                )
                await s.commit()

        # Out-of-range overall_score check enforced at DB level.
        with pytest.raises(IntegrityError):
            async with manager.session_factory() as s:
                s.add(
                    EvaluationCaseResult(
                        run_id=run_a_id,
                        owner_id=alice_id,
                        case_key="bad_score",
                        input_message="hi",
                        overall_score=1.5,
                    )
                )
                await s.commit()

        # Confirm valid Alice rows remain intact.
        async with manager.session_factory() as s:
            runs = (await s.execute(select(EvaluationRun))).scalars().all()
            assert len(runs) == 1
    finally:
        await manager.dispose()


def test_0009_downgrade_blocks_when_evaluation_data_exists(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parent.parent
    db_file = tmp_path / "eval_dg_guard.db"

    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_file.as_posix()}")

    command.upgrade(cfg, "head")

    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "INSERT INTO users (id, email, hashed_password, is_active, is_admin) "
            "VALUES (?, ?, ?, 1, 0)",
            ("00000000-0000-0000-0000-000000000001", "ev@example.com", "$argon2id$stub"),
        )
        conn.execute(
            "INSERT INTO evaluation_datasets (id, owner_id, name, target_type, version) "
            "VALUES (?, ?, ?, 'agent', 1)",
            (
                "00000000-0000-0000-0000-000000000020",
                "00000000-0000-0000-0000-000000000001",
                "Persist DS",
            ),
        )
        conn.commit()

    with pytest.raises(RuntimeError, match=r"evaluation_datasets=1"):
        command.downgrade(cfg, "0008_add_observability_tables")

    with sqlite3.connect(db_file) as conn:
        ver = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert ver == "0009_add_evaluation_and_benchmarking"
        ds_cnt = conn.execute("SELECT COUNT(*) FROM evaluation_datasets").fetchone()[0]
        assert ds_cnt == 1

    # Once emptied, downgrade to 0008 and re-upgrade to head succeed.
    with sqlite3.connect(db_file) as conn:
        conn.execute("DELETE FROM evaluation_datasets")
        conn.commit()

    command.downgrade(cfg, "0008_add_observability_tables")
    command.upgrade(cfg, "head")
