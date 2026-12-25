"""Shared pytest fixtures backed solely by disposable namespaces on local SurrealDB."""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from adapters.surrealdb import (
    SurrealConfig,
    SurrealDatabase,
    apply_surrealdb_schema,
    make_surreal_uow_factory,
)
from ecb.config import Settings
from ecb.domain.enums import Role
from ecb.security.context import CallerContext
from ecb.services.container import ServiceContainer, build_container


def _load_surreal_test_creds() -> tuple[str, str, str]:
    url = os.environ.get("ECB_TEST_SURREALDB_URL", "").strip()
    user = os.environ.get("ECB_TEST_SURREALDB_USERNAME", "").strip()
    pw = os.environ.get("ECB_TEST_SURREALDB_PASSWORD", "").strip()
    if url and user and pw:
        return url, user, pw
    creds_path = Path(".ecb/local_surreal.json")
    if creds_path.is_file():
        data = json.loads(creds_path.read_text(encoding="utf-8"))
        return (
            url or "ws://127.0.0.1:8010/rpc",
            user or str(data["username"]),
            pw or str(data["password"]),
        )
    return url, user, pw


@pytest.fixture()
def surreal_settings() -> Iterator[Settings]:
    url, user, pw = _load_surreal_test_creds()
    if not url:
        pytest.skip(
            "Set ECB_TEST_SURREALDB_URL (or start local SurrealDB with .ecb/local_surreal.json)"
        )
    tag = f"ecb_t_{uuid.uuid4().hex[:10]}"
    settings = Settings(
        surrealdb_url=url,
        surrealdb_namespace=tag,
        surrealdb_database=tag,
        surrealdb_username=user,
        surrealdb_password=pw,
        auth_enabled=True,
        allowed_hosts="127.0.0.1,localhost,testserver",
    )
    yield settings
    cleanup_db = SurrealDatabase(
        SurrealConfig(url=url, namespace=tag, database=tag, username=user, password=pw)
    )
    try:
        cleanup_db.query_raw_checked(f"REMOVE DATABASE IF EXISTS {tag};")
        cleanup_db.query_raw_checked(f"REMOVE NAMESPACE IF EXISTS {tag};")
    except Exception:
        pass
    finally:
        cleanup_db.close()


@pytest.fixture()
def surreal_db(surreal_settings: Settings) -> Iterator[SurrealDatabase]:
    db = SurrealDatabase(
        SurrealConfig(
            url=surreal_settings.surrealdb_url,
            namespace=surreal_settings.surrealdb_namespace,
            database=surreal_settings.surrealdb_database,
            username=surreal_settings.surrealdb_username,
            password=surreal_settings.surrealdb_password,
        )
    )
    apply_surrealdb_schema(db)
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def container(
    surreal_settings: Settings, surreal_db: SurrealDatabase
) -> Iterator[ServiceContainer]:
    svc = build_container(surreal_settings, surreal_db=surreal_db)
    try:
        yield svc
    finally:
        svc.close()


@pytest.fixture()
def uow_factory(surreal_db: SurrealDatabase) -> Callable[[], object]:
    return make_surreal_uow_factory(surreal_db)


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
