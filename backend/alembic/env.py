"""Alembic migration environment supporting async SQLAlchemy engines."""

from __future__ import annotations

import asyncio
from logging.config import fileConfig
from typing import Any

from alembic.ddl.postgresql import PostgresqlImpl
from sqlalchemy import Column, MetaData, PrimaryKeyConstraint, String, Table, inspect, pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.core.config import get_settings
from app.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Alembic's default alembic_version.version_num is VARCHAR(32), which is too short
# for AgentFlow revision IDs (currently up to 40 chars). Widen to 255 characters.
VERSION_TABLE_NAME = "alembic_version"
VERSION_NUM_LENGTH = 255


def _build_version_table(
    version_table: str = VERSION_TABLE_NAME,
    version_table_schema: str | None = None,
    version_table_pk: bool = True,
) -> Table:
    vt = Table(
        version_table,
        MetaData(),
        Column("version_num", String(VERSION_NUM_LENGTH), nullable=False),
        schema=version_table_schema,
    )
    if version_table_pk:
        vt.append_constraint(PrimaryKeyConstraint("version_num", name=f"{version_table}_pkc"))
    return vt


class _WideVersionPostgresqlImpl(PostgresqlImpl):
    """Supported Alembic 1.14+ hook customizing alembic_version.version_num to VARCHAR(255)."""

    __dialect__ = "postgresql"

    def version_table_impl(
        self,
        *,
        version_table: str,
        version_table_schema: str | None,
        version_table_pk: bool,
        **kw: Any,
    ) -> Table:
        return _build_version_table(version_table, version_table_schema, version_table_pk)


def _get_database_url() -> str:
    """Use an explicit Alembic config URL if provided, otherwise load from Settings."""
    configured_url = config.get_main_option("sqlalchemy.url")
    if configured_url:
        return configured_url
    return get_settings().database_url


def _ensure_version_table_capacity(
    connection: Connection,
    *,
    version_table: str = VERSION_TABLE_NAME,
    version_table_schema: str | None = None,
) -> None:
    """Create alembic_version with VARCHAR(255), or widen an existing PostgreSQL column."""
    inspector = inspect(connection)
    if not inspector.has_table(version_table, schema=version_table_schema):
        _build_version_table(version_table, version_table_schema).create(
            connection, checkfirst=True
        )
        return

    if connection.dialect.name != "postgresql":
        return

    if version_table_schema is not None:
        schema_clause = "table_schema = :schema_name"
        params = {"schema_name": version_table_schema, "table_name": version_table}
    else:
        schema_clause = "table_schema = current_schema()"
        params = {"table_name": version_table}

    current_length = connection.execute(
        text(
            "SELECT character_maximum_length "
            "FROM information_schema.columns "
            f"WHERE {schema_clause} "
            "AND table_name = :table_name "
            "AND column_name = 'version_num'"
        ),
        params,
    ).scalar_one_or_none()

    if current_length is not None and current_length < VERSION_NUM_LENGTH:
        preparer = connection.dialect.identifier_preparer
        qualified_table = preparer.quote(version_table)
        if version_table_schema is not None:
            qualified_table = f"{preparer.quote(version_table_schema)}.{qualified_table}"
        connection.execute(
            text(
                f"ALTER TABLE {qualified_table} "
                f"ALTER COLUMN version_num TYPE VARCHAR({VERSION_NUM_LENGTH})"
            )
        )


def run_migrations_offline() -> None:
    """Run migrations in offline mode (SQL generation without a live DB connection)."""
    url = _get_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    migration_context = context.get_context()

    with context.begin_transaction():
        _ensure_version_table_capacity(
            connection,
            version_table=migration_context.version_table,
            version_table_schema=migration_context.version_table_schema,
        )
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations using an async SQLAlchemy engine."""
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _get_database_url()

    connectable = async_engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in online mode using asyncio."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
