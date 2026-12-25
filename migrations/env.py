"""Alembic migration environment supporting both SQLite (batch mode) and PostgreSQL."""

from __future__ import annotations

from logging.config import fileConfig

from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

from adapters.persistence.orm import Base


def _ensure_sqlite_dir(url: str | None) -> None:
    if not url or not url.startswith("sqlite:///"):
        return
    raw = url.removeprefix("sqlite:///")
    if raw not in ("", ":memory:"):
        Path(raw).parent.mkdir(parents=True, exist_ok=True)

config = context.config

if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode, reusing Config.attributes['connection'] when provided."""
    connectable = config.attributes.get("connection", None)
    if connectable is not None:
        context.configure(
            connection=connectable,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    url = config.get_main_option("sqlalchemy.url")
    _ensure_sqlite_dir(url)
    engine = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
