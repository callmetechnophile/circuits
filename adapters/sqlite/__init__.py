"""SQLite adapter helpers for local offline ECB nodes."""

from __future__ import annotations

from sqlalchemy import Engine, text

from adapters.persistence.database import create_ecb_engine, run_migrations


def init_sqlite_database(database_url: str) -> Engine:
    """Run Alembic migrations and return a WAL-configured SQLite engine."""
    run_migrations(database_url)
    engine = create_ecb_engine(database_url)
    ensure_sqlite_fts(engine)
    return engine


def ensure_sqlite_fts(engine: Engine) -> bool:
    """Create SQLite FTS5 virtual table for context search if supported.

    Returns True if FTS5 is available and initialized, False otherwise.
    """
    if engine.dialect.name != "sqlite":
        return False
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS context_records_fts
                    USING fts5(
                        record_id UNINDEXED,
                        project_id UNINDEXED,
                        key,
                        title,
                        content,
                        category,
                        tags
                    )
                    """
                )
            )
        return True
    except Exception:
        return False
