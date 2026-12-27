"""First-admin provisioning CLI tests."""

from __future__ import annotations

import contextlib
import io
from unittest import mock

import pytest
from sqlalchemy import select

from app.cli.bootstrap_admin import bootstrap_admin, run_bootstrap
from app.core.config import Settings
from app.db.session import DatabaseManager
from app.models import AuditLog
from app.models.user import User


def _make_settings(database_url: str) -> Settings:
    return Settings(
        app_name="AgentFlow API",
        app_version="1.0.0",
        environment="test",
        debug=False,
        log_level="WARNING",
        cors_origins=["http://localhost:3000"],
        database_url=database_url,
        jwt_secret_key="test-only-jwt-secret-key-minimum-32-chars!",
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
        allow_registration=False,
        _env_file=None,
    )


@pytest.mark.anyio
async def test_bootstrap_admin_creates_administrator(
    db_manager: DatabaseManager, test_settings: Settings
) -> None:
    async for session in db_manager.session():
        with (
            mock.patch("app.cli.bootstrap_admin.get_admin_passphrase", return_value="Str0ngPass!"),
            pytest.raises(SystemExit) as exc,
        ):
            await bootstrap_admin(
                session=session, settings=test_settings, email="admin@example.com"
            )
        assert exc.value.code == 0
        await session.commit()
        break

    async for session in db_manager.session():
        result = await session.execute(select(User).where(User.email == "admin@example.com"))
        user = result.scalar_one()
        assert user.is_admin is True
        assert user.is_active is True
        assert user.hashed_password.startswith("$argon2id$")


@pytest.mark.anyio
async def test_bootstrap_admin_refuses_when_admin_exists(
    db_manager: DatabaseManager, test_settings: Settings
) -> None:
    # Pre-seed an administrator.
    async for session in db_manager.session():
        session.add(
            User(
                email="existing@example.com",
                hashed_password="$argon2id$v=19$m=65536,t=3,p=4$x$y",
                is_active=True,
                is_admin=True,
            )
        )
        await session.commit()
        break

    with pytest.raises(SystemExit) as exc:
        async for session in db_manager.session():
            with mock.patch(
                "app.cli.bootstrap_admin.get_admin_passphrase",
                return_value="Str0ngPass!",
            ):
                await bootstrap_admin(
                    session=session, settings=test_settings, email="admin@example.com"
                )
    assert exc.value.code == 1


@pytest.mark.anyio
async def test_bootstrap_admin_refuses_to_promote_non_admin(
    db_manager: DatabaseManager, test_settings: Settings
) -> None:
    # Pre-seed a regular (non-admin) user with the same email.
    async for session in db_manager.session():
        session.add(
            User(
                email="regular@example.com",
                hashed_password="$argon2id$v=19$m=65536,t=3,p=4$x$y",
                is_active=True,
                is_admin=False,
            )
        )
        await session.commit()
        break

    with pytest.raises(SystemExit) as exc:
        async for session in db_manager.session():
            with mock.patch(
                "app.cli.bootstrap_admin.get_admin_passphrase",
                return_value="Str0ngPass!",
            ):
                await bootstrap_admin(
                    session=session, settings=test_settings, email="REGULAR@example.com"
                )
    assert exc.value.code == 1


@pytest.mark.anyio
async def test_bootstrap_admin_normalizes_email(
    db_manager: DatabaseManager, test_settings: Settings
) -> None:
    async for session in db_manager.session():
        with (
            mock.patch("app.cli.bootstrap_admin.get_admin_passphrase", return_value="Str0ngPass!"),
            pytest.raises(SystemExit) as exc,
        ):
            await bootstrap_admin(
                session=session,
                settings=test_settings,
                email="  Admin@Example.COM  ",
            )
        assert exc.value.code == 0
        await session.commit()
        break

    async for session in db_manager.session():
        result = await session.execute(select(User).where(User.is_admin == True))  # noqa: E712
        user = result.scalar_one()
        assert user.email == "admin@example.com"


# ---------------------------------------------------------------------------
# run_bootstrap — the CLI's session-lifecycle entry point (async-for pattern)
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_run_bootstrap_provisions_admin_and_disposes_engine(
    db_manager: DatabaseManager, test_settings: Settings
) -> None:
    # run_bootstrap must drive the managed session generator with the project's
    # ``async for`` pattern, commit the admin + audit row, and dispose the
    # engine on the success exit (SystemExit 0 raised by ``_success``).
    with (
        mock.patch("app.cli.bootstrap_admin.get_admin_passphrase", return_value="Str0ngPass!"),
        mock.patch.object(db_manager, "dispose") as dispose_mock,
        pytest.raises(SystemExit) as exc,
        contextlib.redirect_stdout(io.StringIO()) as stdout,
    ):
        await run_bootstrap(db_manager, settings=test_settings, email="admin@example.com")
    assert exc.value.code == 0
    dispose_mock.assert_awaited_once()
    assert "Str0ngPass!" not in stdout.getvalue()

    async for session in db_manager.session():
        user = (
            await session.execute(select(User).where(User.email == "admin@example.com"))
        ).scalar_one()
        assert user.is_admin is True
        assert user.hashed_password.startswith("$argon2id$")
        audit = (
            await session.execute(select(AuditLog).where(AuditLog.action == "admin_provisioned"))
        ).scalar_one()
        assert audit.resource_type == "user"


@pytest.mark.anyio
async def test_run_bootstrap_refusal_rolls_back_and_disposes(
    db_manager: DatabaseManager, test_settings: Settings
) -> None:
    # Pre-seed an administrator so the CLI must refuse.
    async for session in db_manager.session():
        session.add(
            User(
                email="existing-admin@example.com",
                hashed_password="$argon2id$v=19$m=65536,t=3,p=4$x$y",
                is_active=True,
                is_admin=True,
            )
        )
        await session.commit()
        break

    with (
        mock.patch("app.cli.bootstrap_admin.get_admin_passphrase", return_value="Str0ngPass!"),
        mock.patch.object(db_manager, "dispose") as dispose_mock,
        pytest.raises(SystemExit) as exc,
        contextlib.redirect_stderr(io.StringIO()) as stderr,
    ):
        await run_bootstrap(db_manager, settings=test_settings, email="admin@example.com")
    assert exc.value.code == 1
    dispose_mock.assert_awaited_once()
    assert "Str0ngPass!" not in stderr.getvalue()

    # No second admin was created despite the refusal.
    async for session in db_manager.session():
        admins = (
            (
                await session.execute(select(User).where(User.is_admin == True))  # noqa: E712
            )
            .scalars()
            .all()
        )
        assert [u.email for u in admins] == ["existing-admin@example.com"]


@pytest.mark.anyio
async def test_run_bootstrap_disposes_engine_when_provisioning_fails(
    db_manager: DatabaseManager, test_settings: Settings
) -> None:
    with (
        mock.patch("app.cli.bootstrap_admin.get_admin_passphrase", side_effect=SystemExit(3)),
        mock.patch.object(db_manager, "dispose") as dispose_mock,
        pytest.raises(SystemExit) as exc,
    ):
        await run_bootstrap(db_manager, settings=test_settings, email="admin@example.com")
    assert exc.value.code == 3
    dispose_mock.assert_awaited_once()

    # Failure rolled back cleanly: the users table is still empty.
    async for session in db_manager.session():
        assert (await session.execute(select(User))).scalars().all() == []


@pytest.mark.anyio
async def test_get_admin_passphrase_confirmation_mismatch_rolls_back(
    db_manager: DatabaseManager, test_settings: Settings
) -> None:
    # Simulate a mid-flow rejection (e.g. confirmation mismatch raising before
    # any DB write) and assert the engine is still disposed and nothing is written.
    with (
        mock.patch("app.cli.bootstrap_admin.get_admin_passphrase", side_effect=SystemExit(4)),
        mock.patch.object(db_manager, "dispose") as dispose_mock,
        pytest.raises(SystemExit) as exc,
    ):
        await run_bootstrap(db_manager, settings=test_settings, email="admin@example.com")
    assert exc.value.code == 4
    dispose_mock.assert_awaited_once()
    async for session in db_manager.session():
        assert (await session.execute(select(User))).scalars().all() == []


# ---------------------------------------------------------------------------
# Advisory transaction-lock behaviour (PostgreSQL only; no-op on SQLite)
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_advisory_lock_sql_is_postgresql_only() -> None:
    """``pg_advisory_xact_lock`` is PostgreSQL-only; the branch is skipped on SQLite.

    We drive ``bootstrap_admin`` with a fully-mocked session whose
    ``scalar_one_or_none`` returns a truthy value, so the flow refuses at the
    "an administrator already exists" check (SystemExit 1). The advisory lock
    is acquired at the very top of ``bootstrap_admin``, before that check, so
    we can assert whether the lock statement was issued per dialect without
    reaching the user-insertion path.
    """
    from sqlalchemy.sql import TextClause

    from app.cli import bootstrap_admin as module

    lock_key = module._BOOTSTRAP_ADVISORY_LOCK_KEY
    assert 0 <= lock_key <= 2**31 - 1  # pg_advisory_xact_lock takes an int32

    for url, expect_lock in (
        ("postgresql+asyncpg://user:pw@localhost:5432/agentflow", True),
        ("sqlite+aiosqlite:///:memory:", False),
    ):
        settings = _make_settings(url)
        session = mock.AsyncMock()
        session.execute.return_value = mock.MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = mock.MagicMock()

        with pytest.raises(SystemExit) as exc:
            await bootstrap_admin(session=session, settings=settings, email="admin@example.com")

        assert exc.value.code == 1
        executed = [c.args[0] for c in session.execute.await_args_list]
        if expect_lock:
            # The lock statement must be an executable SQLAlchemy object
            # (text(...)), never a raw string — a bare str triggers
            # sqlalchemy.exc.ArgumentError on modern SQLAlchemy.
            lock_statements = [s for s in executed if isinstance(s, TextClause)]
            assert len(lock_statements) == 1
            assert f"SELECT pg_advisory_xact_lock({lock_key})" in lock_statements[0].text
        else:
            assert not any(isinstance(s, TextClause) for s in executed)
