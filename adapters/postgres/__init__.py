"""PostgreSQL adapter helpers for cloud authoritative ECB nodes."""

from __future__ import annotations

from sqlalchemy import Engine

from adapters.persistence.database import create_ecb_engine, run_migrations


def init_postgres_database(database_url: str) -> Engine:
    """Run Alembic migrations and return a PostgreSQL SQLAlchemy engine."""
    if not database_url.startswith(("postgresql", "postgres")):
        raise ValueError(
            f"Expected a PostgreSQL database URL, got dialect prefix in '{database_url[:20]}...'"
        )
    run_migrations(database_url)
    return create_ecb_engine(database_url)
