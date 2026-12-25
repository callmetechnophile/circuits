"""Shared pytest fixtures using disposable Alembic-migrated SQLite databases."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine

from adapters.persistence.database import create_session_factory
from adapters.persistence.uow import make_uow_factory
from adapters.sqlite import init_sqlite_database
from ecb.domain.enums import Role
from ecb.security.context import CallerContext


@pytest.fixture()
def temp_db_path(tmp_path: Path) -> Path:
    return tmp_path / "ecb_test.db"


@pytest.fixture()
def sqlite_url(temp_db_path: Path) -> str:
    return f"sqlite:///{temp_db_path.as_posix()}"


@pytest.fixture()
def engine(sqlite_url: str) -> Iterator[Engine]:
    eng = init_sqlite_database(sqlite_url)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture()
def uow_factory(engine: Engine):
    sf = create_session_factory(engine)
    return make_uow_factory(sf)


@pytest.fixture()
def admin_caller() -> CallerContext:
    return CallerContext(
        client_id="admin-test",
        origin="test",
        roles=frozenset({Role.ADMIN}),
        is_admin=True,
    )


@pytest.fixture()
def reader_caller() -> CallerContext:
    return CallerContext(
        client_id="reader-test",
        origin="test",
        roles=frozenset({Role.READER}),
        is_admin=False,
    )
