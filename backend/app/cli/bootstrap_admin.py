"""First-admin provisioning CLI.

Usage (from backend/):

    python -m app.cli.bootstrap_admin --email admin@example.com

The password is read interactively via getpass (never accepted on the command
line and never logged). Creates the first administrator with is_admin=True.

This is an operator-only CLI, not a public API endpoint. It works with
AGENTFLOW_ALLOW_REGISTRATION=false and refuses to run once an administrator
already exists.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys
from typing import NoReturn

from sqlalchemy import select, text

from app.core.config import Settings
from app.core.security import hash_password
from app.db.session import DatabaseManager
from app.models.user import User
from app.services.organization_service import OrganizationService

# Fixed PostgreSQL advisory transaction-lock key (int32-safe). Serializes all
# concurrent bootstrap attempts so exactly one admin is created.
_BOOTSTRAP_ADVISORY_LOCK_KEY = 20260627


def _fail(message: str) -> NoReturn:
    print(f"bootstrap-admin: error: {message}", file=sys.stderr)
    raise SystemExit(1)


def _success(message: str) -> NoReturn:
    print(f"bootstrap-admin: {message}")
    raise SystemExit(0)


def get_admin_passphrase() -> str:
    """Read and confirm the administrator password without echo."""
    password = getpass.getpass("Enter admin password: ")
    confirm = getpass.getpass("Confirm admin password: ")
    if password != confirm:
        _fail("password confirmation did not match")
    if len(password) < 8:
        _fail("password must be at least 8 characters")
    return password


async def bootstrap_admin(
    *,
    session,
    settings: Settings,
    email: str,
) -> None:
    """Provision the first administrator in a serialized transaction.

    Raises SystemExit on refusal or success (never returns normally on a
    terminal outcome).
    """
    normalized_email = email.strip().lower()

    # Serialize all concurrent bootstrap attempts at the database level.
    # pg_advisory_xact_lock is transaction-scoped: released on commit/rollback,
    # so a blocked caller re-checks state after the winner commits. SQLite has
    # no advisory locks; single-connection tests do not require it, and
    # PostgreSQL is the production dialect.
    if str(settings.database_url).startswith("postgresql+asyncpg://"):
        await session.execute(text(f"SELECT pg_advisory_xact_lock({_BOOTSTRAP_ADVISORY_LOCK_KEY})"))

    # Fail-closed: if any administrator already exists, refuse.
    existing_admin = (
        await session.execute(select(User).where(User.is_admin == True))  # noqa: E712
    ).scalar_one_or_none()
    if existing_admin is not None:
        _fail("an administrator already exists; refusing to provision another")

    # If the requested email belongs to a non-admin account, refuse clearly.
    # Never silently promote an existing user.
    target = (
        await session.execute(select(User).where(User.email == normalized_email))
    ).scalar_one_or_none()
    if target is not None and not target.is_admin:
        _fail(
            f"email {normalized_email!r} already belongs to a non-admin account; "
            "refusing to promote"
        )
    if target is not None and target.is_admin:
        _success(f"administrator already exists for {normalized_email}")

    # Create the administrator (hashed with existing Argon2id implementation).
    user = User(
        email=normalized_email,
        hashed_password=hash_password(get_admin_passphrase()),
        is_active=True,
        is_admin=True,
    )
    session.add(user)
    await session.flush()

    # Record the provisioning event in the same transaction. organization_id is
    # nullable (audit_logs.organization_id supports NULL for system/global
    # events); actor_id is None because no administrator exists yet.
    audit = OrganizationService(session)
    await audit.record_audit(
        organization_id=None,
        actor_id=None,
        action="admin_provisioned",
        resource_type="user",
        resource_id=str(user.id),
        metadata={"email": normalized_email},
    )

    # Commit before terminating so the provisioned administrator and audit event
    # are persisted even though we exit via SystemExit (which skips any caller
    # side commit). _fail paths intentionally roll back on context exit.
    await session.commit()

    _success(f"administrator provisioned for {normalized_email}")


async def run_bootstrap(db_manager: DatabaseManager, *, settings: Settings, email: str) -> None:
    """Drive first-admin provisioning through the managed session lifecycle.

    ``DatabaseManager.session`` is an async *generator*, not an async context
    manager, so the session is acquired with the project's ``async for`` pattern
    (see ``app.api.deps.get_db_session``). The engine is disposed on every exit
    path — including the ``SystemExit`` that ``bootstrap_admin`` raises on
    success (code 0) and refusal (code 1) — and that exit then propagates to the
    caller, preserving the CLI exit code.
    """
    try:
        async for session in db_manager.session():
            await bootstrap_admin(session=session, settings=settings, email=email)
    finally:
        await db_manager.dispose()


def main(argv: list[str] | None = None) -> NoReturn:
    parser = argparse.ArgumentParser(
        description="Provision the first AgentFlow administrator (operator CLI)."
    )
    parser.add_argument(
        "--email",
        required=True,
        help="Email address for the first administrator account.",
    )
    args = parser.parse_args(argv)

    settings = Settings()
    db_manager = DatabaseManager(settings)
    asyncio.run(run_bootstrap(db_manager, settings=settings, email=args.email))


if __name__ == "__main__":
    main()
