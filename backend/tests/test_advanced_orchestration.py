"""Sprint 12 tests: parallel fan-out, supervisor delegation, tool narrowing, retries, migration."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from alembic import command
from app.core.errors import AppError
from app.core.security import hash_password
from app.db.base import Base
from app.models.agent import Agent
from app.models.user import User
from app.models.workflow import Workflow
from app.models.workflow_execution import WorkflowExecution
from app.models.workflow_node import WorkflowNode
from app.models.workflow_step import WorkflowStep
from app.workflows.compiler import LangGraphWorkflowCompiler
from app.workflows.executor import WorkflowNodeExecutor
from app.workflows.persistence import WorkflowPersistenceService
from app.workflows.schemas import WorkflowEdgeCreate, WorkflowNodeConfig, WorkflowNodeCreate
from app.workflows.validation import WorkflowValidationService


def _make_state(original: str = "hello orchestration") -> dict:
    return {
        "workflow_execution_id": str(uuid4()),
        "original_input": original,
        "node_outputs": {},
        "completed_nodes": [],
        "current_node_key": None,
        "last_output": "",
        "step_results": [],
        "route_decisions": [],
        "error_code": None,
        "error_message": None,
    }


async def _seed_owner_agents_execution(
    session: AsyncSession,
) -> tuple[User, Agent, Agent, Agent, Workflow, WorkflowExecution]:
    user = User(email=f"s12-{uuid4()}@example.com", hashed_password=hash_password("Passw0rd!123"))
    session.add(user)
    await session.flush()

    sup = Agent(
        owner_id=user.id,
        name="Supervisor",
        system_prompt="Coordinate",
        provider="ollama",
        model_name="phi3:mini",
    )
    w1 = Agent(
        owner_id=user.id,
        name="Researcher",
        system_prompt="Research",
        provider="ollama",
        model_name="phi3:mini",
    )
    w2 = Agent(
        owner_id=user.id,
        name="Writer",
        system_prompt="Write",
        provider="ollama",
        model_name="phi3:mini",
    )
    session.add_all([sup, w1, w2])
    await session.flush()

    wf = Workflow(owner_id=user.id, name="S12 WF", is_active=True)
    session.add(wf)
    await session.flush()

    ex = WorkflowExecution(
        workflow_id=wf.id,
        owner_id=user.id,
        status="running",
        input_json={"message": "hello"},
        total_nodes=3,
        completed_nodes=0,
    )
    session.add(ex)
    await session.commit()
    return user, sup, w1, w2, wf, ex


def test_validation_parallel_fanout_and_supervisor_rules() -> None:
    validator = WorkflowValidationService()
    sup_id, w1_id = uuid4(), uuid4()

    # Parallel fan-out with plain unconditional edges is valid.
    nodes = [
        WorkflowNodeCreate(key="start", type="start"),
        WorkflowNodeCreate(key="b1", type="agent", agent_id=w1_id),
        WorkflowNodeCreate(key="b2", type="agent", agent_id=w1_id),
        WorkflowNodeCreate(
            key="join",
            type="agent",
            agent_id=sup_id,
            config=WorkflowNodeConfig(prompt_template="{{steps.b1.output}} + {{steps.b2.output}}"),
        ),
        WorkflowNodeCreate(key="end", type="end"),
    ]
    edges = [
        WorkflowEdgeCreate(source="start", target="b1"),
        WorkflowEdgeCreate(source="start", target="b2"),
        WorkflowEdgeCreate(source="b1", target="join"),
        WorkflowEdgeCreate(source="b2", target="join"),
        WorkflowEdgeCreate(source="join", target="end"),
    ]
    assert "join" in validator.validate_graph(nodes=nodes, edges=edges)

    # Supervisor missing delegates is rejected.
    with pytest.raises(AppError, match="delegate_agent_id"):
        validator.validate_graph(
            nodes=[
                WorkflowNodeCreate(key="start", type="start"),
                WorkflowNodeCreate(key="sup", type="supervisor", agent_id=sup_id),
                WorkflowNodeCreate(key="end", type="end"),
            ],
            edges=[
                WorkflowEdgeCreate(source="start", target="sup"),
                WorkflowEdgeCreate(source="sup", target="end"),
            ],
        )

    # Duplicate delegate IDs rejected by Pydantic.
    with pytest.raises(ValueError, match="Duplicate delegate_agent_id"):
        WorkflowNodeConfig(delegate_agent_ids=[w1_id, w1_id])


async def test_parallel_fanout_and_join_merges_state(tmp_path: Path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 's12_par.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with factory() as session:
            user, sup, w1, w2, _wf, ex = await _seed_owner_agents_execution(session)

            seen_overrides: list[set[str] | None] = []

            async def fake_run_agent(*, owner_id, agent_id, message, allowed_tools_override=None):
                seen_overrides.append(allowed_tools_override)
                await asyncio.sleep(0.01)
                if agent_id == w1.id:
                    out = "facts-from-w1"
                elif agent_id == w2.id:
                    out = "draft-from-w2"
                else:
                    out = f"joined({message})"
                return SimpleNamespace(
                    id=uuid4(),
                    output_message=out,
                    model_name="phi3:mini",
                    provider="ollama",
                    tool_calls=[],
                )

            agent_svc = SimpleNamespace(run_agent=AsyncMock(side_effect=fake_run_agent))
            executor = WorkflowNodeExecutor(
                owner_id=user.id,
                execution=ex,
                agent_execution_service=agent_svc,  # type: ignore[arg-type]
                persistence=WorkflowPersistenceService(session),
                max_agent_steps=10,
                max_state_bytes=65536,
            )
            nodes = [
                WorkflowNodeCreate(key="start", type="start"),
                WorkflowNodeCreate(
                    key="b1",
                    type="agent",
                    agent_id=w1.id,
                    config=WorkflowNodeConfig(allowed_tools=["calculator"]),
                ),
                WorkflowNodeCreate(key="b2", type="agent", agent_id=w2.id),
                WorkflowNodeCreate(
                    key="join",
                    type="agent",
                    agent_id=sup.id,
                    config=WorkflowNodeConfig(
                        prompt_template="{{steps.b1.output}} | {{steps.b2.output}}"
                    ),
                ),
                WorkflowNodeCreate(key="end", type="end"),
            ]
            edges = [
                WorkflowEdgeCreate(source="start", target="b1"),
                WorkflowEdgeCreate(source="start", target="b2"),
                WorkflowEdgeCreate(source="b1", target="join"),
                WorkflowEdgeCreate(source="b2", target="join"),
                WorkflowEdgeCreate(source="join", target="end"),
            ]
            graph = LangGraphWorkflowCompiler().compile(
                nodes=nodes,
                edges=edges,
                node_executor=executor,
            )
            final_state = await graph.ainvoke(_make_state("topic"))
            assert final_state["node_outputs"]["b1"] == "facts-from-w1"
            assert final_state["node_outputs"]["b2"] == "draft-from-w2"
            assert final_state["node_outputs"]["join"] == "joined(facts-from-w1 | draft-from-w2)"
            assert {"calculator"} in seen_overrides
    finally:
        await engine.dispose()


async def test_supervisor_delegation_lineage_loop_detection_and_security(tmp_path: Path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 's12_sup.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with factory() as session:
            user, sup, w1, w2, _wf, ex = await _seed_owner_agents_execution(session)

            sup_calls = 0

            async def fake_run(*, owner_id, agent_id, message, allowed_tools_override=None):
                nonlocal sup_calls
                if agent_id == sup.id:
                    sup_calls += 1
                    if sup_calls == 1:
                        out = (
                            f'{{"action":"delegate","worker_agent_id":"{w1.id}",'
                            '"task":"find data"}'
                        )
                    elif sup_calls == 2:
                        out = '{"action":"finish","final_answer":"synthesized answer"}'
                    elif sup_calls == 3:
                        # Attempt unauthorized delegate outside allowlist
                        out = f'{{"action":"delegate","worker_agent_id":"{uuid4()}","task":"evil"}}'
                    else:
                        out = '{"action":"finish","final_answer":"ok"}'
                elif agent_id == w1.id:
                    out = "research-result"
                else:
                    out = f"w2:{message[:20]}"
                return SimpleNamespace(
                    id=uuid4(),
                    output_message=out,
                    model_name="phi3:mini",
                    provider="ollama",
                    tool_calls=[],
                )

            executor = WorkflowNodeExecutor(
                owner_id=user.id,
                execution=ex,
                agent_execution_service=SimpleNamespace(run_agent=AsyncMock(side_effect=fake_run)),  # type: ignore[arg-type]
                persistence=WorkflowPersistenceService(session),
                max_agent_steps=10,
                max_state_bytes=65536,
                agent_names={sup.id: "Supervisor", w1.id: "Researcher", w2.id: "Writer"},
            )
            sup_node = WorkflowNodeCreate(
                key="lead",
                type="supervisor",
                agent_id=sup.id,
                config=WorkflowNodeConfig(
                    delegate_agent_ids=[w1.id, w2.id],
                    max_delegations=3,
                    delegation_strategy="auto",
                ),
            )
            res = await executor.run_supervisor_node(sup_node, _make_state("brief"))
            assert res["last_output"] == "synthesized answer"

            steps = list(
                (
                    await session.execute(
                        select(WorkflowStep)
                        .where(WorkflowStep.workflow_execution_id == ex.id)
                        .order_by(WorkflowStep.sequence_number)
                    )
                )
                .scalars()
                .all()
            )
            parent = next(s for s in steps if s.node_key == "lead")
            children = [s for s in steps if s.parent_step_id == parent.id]
            assert len(children) == 1
            assert children[0].agent_id == w1.id
            assert children[0].task_metadata_json["role"] == "delegate"

            # Unauthorized delegation must be blocked with 403.
            with pytest.raises(AppError) as exc_info:
                await executor.run_supervisor_node(sup_node, _make_state("brief"))
            assert exc_info.value.code == "unauthorized_delegate"

            # Round-robin deterministic strategy runs both workers in order.
            rr_node = WorkflowNodeCreate(
                key="rr_lead",
                type="supervisor",
                agent_id=sup.id,
                config=WorkflowNodeConfig(
                    delegate_agent_ids=[w1.id, w2.id],
                    max_delegations=2,
                    delegation_strategy="round_robin",
                ),
            )
            rr_res = await executor.run_supervisor_node(rr_node, _make_state("topic"))
            assert rr_res["step_results"][0]["delegations_completed"] == 2
    finally:
        await engine.dispose()


async def test_agent_node_retry_and_timeout_controls(tmp_path: Path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 's12_retry.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with factory() as session:
            user, _sup, w1, _w2, _wf, ex = await _seed_owner_agents_execution(session)

            attempts = 0

            async def flaky_run(*, owner_id, agent_id, message, allowed_tools_override=None):
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    raise AppError("temporary failure", code="provider_error", status_code=502)
                return SimpleNamespace(
                    id=uuid4(),
                    output_message="recovered",
                    model_name="phi3:mini",
                    provider="ollama",
                    tool_calls=[],
                )

            executor = WorkflowNodeExecutor(
                owner_id=user.id,
                execution=ex,
                agent_execution_service=SimpleNamespace(run_agent=AsyncMock(side_effect=flaky_run)),  # type: ignore[arg-type]
                persistence=WorkflowPersistenceService(session),
                max_agent_steps=10,
                max_state_bytes=65536,
            )
            node = WorkflowNodeCreate(
                key="flaky",
                type="agent",
                agent_id=w1.id,
                config=WorkflowNodeConfig(max_retries=1, timeout_seconds=10),
            )
            res = await executor.run_node(node, _make_state("go"))
            assert res["last_output"] == "recovered"
            assert res["step_results"][0]["attempts"] == 2

            async def slow_run(*, owner_id, agent_id, message, allowed_tools_override=None):
                await asyncio.sleep(2.0)
                return SimpleNamespace(
                    id=uuid4(),
                    output_message="late",
                    model_name="phi3:mini",
                    provider="ollama",
                    tool_calls=[],
                )

            timeout_exec = WorkflowNodeExecutor(
                owner_id=user.id,
                execution=ex,
                agent_execution_service=SimpleNamespace(run_agent=AsyncMock(side_effect=slow_run)),  # type: ignore[arg-type]
                persistence=WorkflowPersistenceService(session),
                max_agent_steps=10,
                max_state_bytes=65536,
            )
            timeout_node = WorkflowNodeCreate(
                key="slow",
                type="agent",
                agent_id=w1.id,
                config=WorkflowNodeConfig(max_retries=0, timeout_seconds=1),
            )
            with pytest.raises(AppError) as exc_info:
                await timeout_exec.run_node(timeout_node, _make_state("go"))
            assert exc_info.value.code == "workflow_node_timeout"
    finally:
        await engine.dispose()


def test_migration_0010_roundtrip_and_downgrade_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "mig0010.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    monkeypatch.setenv("AGENTFLOW_DATABASE_URL", db_url)
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "0010_add_advanced_orchestration")

    async def _check_and_block() -> None:
        engine = create_async_engine(db_url)
        async with engine.begin() as conn:
            res = await conn.execute(text("SELECT version_num FROM alembic_version"))
            assert res.scalar_one() == "0010_add_advanced_orchestration"
            # Verify supervisor node row blocks unsafe downgrade.
            uid, wfid, nid = str(uuid4()), str(uuid4()), str(uuid4())
            await conn.execute(
                text(
                    "INSERT INTO users (id, email, hashed_password, is_active, is_admin) "
                    "VALUES (:id, 'm10@example.com', 'hash', 1, 0)"
                ),
                {"id": uid},
            )
            await conn.execute(
                text(
                    "INSERT INTO workflows (id, owner_id, name, is_active) "
                    "VALUES (:id, :oid, 'wf', 1)"
                ),
                {"id": wfid, "oid": uid},
            )
            await conn.execute(
                text(
                    "INSERT INTO workflow_nodes (id, workflow_id, node_key, node_type) "
                    "VALUES (:id, :wfid, 'sup', 'supervisor')"
                ),
                {"id": nid, "wfid": wfid},
            )
        await engine.dispose()

    asyncio.run(_check_and_block())
    with pytest.raises(RuntimeError, match="supervisor workflow_node"):
        command.downgrade(cfg, "0009_add_evaluation_and_benchmarking")

    async def _cleanup_row() -> None:
        engine = create_async_engine(db_url)
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM workflow_nodes WHERE node_type = 'supervisor'"))
        await engine.dispose()

    asyncio.run(_cleanup_row())
    command.downgrade(cfg, "0009_add_evaluation_and_benchmarking")
    command.upgrade(cfg, "0010_add_advanced_orchestration")
    assert WorkflowNode.__tablename__ == "workflow_nodes"
