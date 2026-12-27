"""Sprint 14 tests: organizations, RBAC, tenant isolation, last-owner guard, audit logs, 0011."""

from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from alembic import command
from app.core.config import Settings
from app.db.base import Base
from app.main import create_app


async def _register_and_login(client: AsyncClient, email: str, password: str = "Passw0rd!123"):
    r = await client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    lr = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert lr.status_code == 200, lr.text
    token = lr.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, r.json()["id"]


async def test_organizations_rbac_isolation_audit_and_quotas(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 's14_org.db'}"
    settings = Settings(
        database_url=db_url,
        jwt_secret_key="s14-test-secret-key-with-sufficient-entropy-012345",
        environment="test",
        allow_registration=True,
    )
    app = create_app(settings=settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        async with app.state.db.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        owner_h, _owner_id = await _register_and_login(client, "owner@example.com")
        viewer_h, _viewer_id = await _register_and_login(client, "viewer@example.com")
        outsider_h, _outsider_id = await _register_and_login(client, "outsider@example.com")

        # Owner creates org.
        create_res = await client.post(
            "/api/v1/organizations",
            json={"name": "Acme AI", "slug": "acme-ai", "max_agents": 10},
            headers=owner_h,
        )
        assert create_res.status_code == 201, create_res.text
        org_id = create_res.json()["id"]
        assert create_res.json()["role"] == "owner"

        # Duplicate slug rejected.
        dup = await client.post(
            "/api/v1/organizations",
            json={"name": "Acme 2", "slug": "acme-ai"},
            headers=owner_h,
        )
        assert dup.status_code == 409

        # Outsider receives uniform 404 (no tenant existence leakage).
        assert (
            await client.get(f"/api/v1/organizations/{org_id}", headers=outsider_h)
        ).status_code == 404
        assert (
            await client.get(f"/api/v1/organizations/{org_id}/audit-logs", headers=outsider_h)
        ).status_code == 404

        # Add viewer member.
        add_res = await client.post(
            f"/api/v1/organizations/{org_id}/members",
            json={"email": "viewer@example.com", "role": "viewer"},
            headers=owner_h,
        )
        assert add_res.status_code == 201, add_res.text
        viewer_member_id = add_res.json()["id"]

        # Viewer can read org & usage, cannot manage members or read audit logs.
        assert (
            await client.get(f"/api/v1/organizations/{org_id}/usage", headers=viewer_h)
        ).status_code == 200
        assert (
            await client.patch(
                f"/api/v1/organizations/{org_id}",
                json={"name": "Hacked"},
                headers=viewer_h,
            )
        ).status_code == 403
        assert (
            await client.get(f"/api/v1/organizations/{org_id}/audit-logs", headers=viewer_h)
        ).status_code == 403

        # Owner cannot demote or remove self when last owner.
        members = (
            await client.get(f"/api/v1/organizations/{org_id}/members", headers=owner_h)
        ).json()
        owner_member_id = next(m["id"] for m in members if m["role"] == "owner")
        demote = await client.patch(
            f"/api/v1/organizations/{org_id}/members/{owner_member_id}",
            json={"role": "admin"},
            headers=owner_h,
        )
        assert demote.status_code == 409
        assert demote.json()["error"]["code"] == "cannot_remove_last_owner"

        # Owner promotes viewer -> admin, checks audit logs, then removes member.
        prom = await client.patch(
            f"/api/v1/organizations/{org_id}/members/{viewer_member_id}",
            json={"role": "admin"},
            headers=owner_h,
        )
        assert prom.status_code == 200
        audit = (
            await client.get(f"/api/v1/organizations/{org_id}/audit-logs", headers=owner_h)
        ).json()
        actions = {item["action"] for item in audit["items"]}
        assert {"organization_created", "member_added", "member_role_updated"} <= actions

        rm = await client.delete(
            f"/api/v1/organizations/{org_id}/members/{viewer_member_id}",
            headers=owner_h,
        )
        assert rm.status_code == 204


async def test_last_owner_cannot_demote_self(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'last_owner_demote.db'}"
    settings = Settings(
        database_url=db_url,
        jwt_secret_key="s14-test-secret-key-with-sufficient-entropy-012345",
        environment="test",
        allow_registration=True,
    )
    app = create_app(settings=settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        async with app.state.db.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        owner_h, _owner_id = await _register_and_login(client, "owner@example.com")
        create_res = await client.post(
            "/api/v1/organizations",
            json={"name": "Acme AI", "slug": "acme-ai", "max_agents": 10},
            headers=owner_h,
        )
        assert create_res.status_code == 201
        org_id = create_res.json()["id"]

        members = (await client.get(f"/api/v1/organizations/{org_id}/members", headers=owner_h)).json()
        owner_member_id = next(m["id"] for m in members if m["role"] == "owner")
        demote = await client.patch(
            f"/api/v1/organizations/{org_id}/members/{owner_member_id}",
            json={"role": "admin"},
            headers=owner_h,
        )
        assert demote.status_code == 409
        assert demote.json()["error"]["code"] == "cannot_remove_last_owner"


async def test_last_owner_cannot_be_removed(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'last_owner_remove.db'}"
    settings = Settings(
        database_url=db_url,
        jwt_secret_key="s14-test-secret-key-with-sufficient-entropy-012345",
        environment="test",
        allow_registration=True,
    )
    app = create_app(settings=settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        async with app.state.db.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        owner_h, _owner_id = await _register_and_login(client, "owner@example.com")
        create_res = await client.post(
            "/api/v1/organizations",
            json={"name": "Acme AI", "slug": "acme-ai", "max_agents": 10},
            headers=owner_h,
        )
        assert create_res.status_code == 201
        org_id = create_res.json()["id"]

        members = (await client.get(f"/api/v1/organizations/{org_id}/members", headers=owner_h)).json()
        owner_member_id = next(m["id"] for m in members if m["role"] == "owner")
        rm = await client.delete(
            f"/api/v1/organizations/{org_id}/members/{owner_member_id}",
            headers=owner_h,
        )
        assert rm.status_code == 409
        assert rm.json()["error"]["code"] == "cannot_remove_last_owner"


async def test_multi_owner_org_can_demote_one_owner(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'multi_owner.db'}"
    settings = Settings(
        database_url=db_url,
        jwt_secret_key="s14-test-secret-key-with-sufficient-entropy-012345",
        environment="test",
        allow_registration=True,
    )
    app = create_app(settings=settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        async with app.state.db.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        owner_h, _owner_id = await _register_and_login(client, "owner@example.com")
        other_h, other_id = await _register_and_login(client, "other@example.com")
        create_res = await client.post(
            "/api/v1/organizations",
            json={"name": "Acme AI", "slug": "acme-ai", "max_agents": 10},
            headers=owner_h,
        )
        assert create_res.status_code == 201
        org_id = create_res.json()["id"]

        add_res = await client.post(
            f"/api/v1/organizations/{org_id}/members",
            json={"email": "other@example.com", "role": "owner"},
            headers=owner_h,
        )
        assert add_res.status_code == 201
        other_member_id = add_res.json()["id"]

        # Demote the second owner down to admin; first owner remains.
        demote = await client.patch(
            f"/api/v1/organizations/{org_id}/members/{other_member_id}",
            json={"role": "admin"},
            headers=owner_h,
        )
        assert demote.status_code == 200, demote.text
        assert demote.json()["role"] == "admin"

        members = (await client.get(f"/api/v1/organizations/{org_id}/members", headers=owner_h)).json()
        owners = [m for m in members if m["role"] == "owner"]
        assert len(owners) == 1


def test_migration_0011_roundtrip_and_downgrade_guard(tmp_path: Path) -> None:
    db_file = tmp_path / "mig0011.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    async def _seed_org() -> None:
        engine = create_async_engine(db_url)
        async with engine.begin() as conn:
            assert (
                await conn.execute(text("SELECT version_num FROM alembic_version"))
            ).scalar_one() == "0012_audit_log_trigger_and_composite_fks"
            await conn.execute(
                text("INSERT INTO organizations (id, name, slug) VALUES (:id, 'Org', 'org-1')"),
                {"id": str(uuid4())},
            )
        await engine.dispose()

    asyncio.run(_seed_org())
    with pytest.raises(RuntimeError, match="organization"):
        command.downgrade(cfg, "0010_add_advanced_orchestration")

    async def _clear_org() -> None:
        engine = create_async_engine(db_url)
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM organizations"))
        await engine.dispose()

    asyncio.run(_clear_org())
    command.downgrade(cfg, "0010_add_advanced_orchestration")
    command.upgrade(cfg, "head")
    _ = AsyncSession, async_sessionmaker
