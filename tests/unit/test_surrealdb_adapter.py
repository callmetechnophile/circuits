"""Unit tests for local SurrealDB adapter helpers, config, redaction, and SQLite migrator."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from adapters.surrealdb.client import (
    SurrealConfig,
    SurrealDatabase,
    _extract_error_messages,
    _raise_for_errors,
)
from adapters.surrealdb.repositories import _doc_id
from adapters.surrealdb.server import LocalSurrealManager, LocalSurrealServerSpec
from adapters.surrealdb.sqlite_migrator import (
    _normalize_for_checksum,
    canonical_table_checksum,
    migrate_sqlite_to_surrealdb,
)
from adapters.surrealdb.uow import SurrealUnitOfWork
from ecb.config import Settings
from ecb.domain.exceptions import ConflictError


@dataclass
class _FakeRecordID:
    table_name: str
    record_id: str


def test_surreal_config_redacts_password_in_repr() -> None:
    cfg = SurrealConfig(
        url="ws://127.0.0.1:8010/rpc",
        namespace="ecb_ns",
        database="ecb_db",
        username="ecb_local",
        password="super-secret-password-value",
    )
    rendered = repr(cfg)
    assert "super-secret-password-value" not in rendered
    assert "[REDACTED]" in rendered
    assert "ecb_ns" in rendered


def test_local_settings_have_no_cloud_or_postgres_fields() -> None:
    s = Settings()
    assert not hasattr(s, "cloud_database_url")
    assert not hasattr(s, "cloud_api_url")
    assert not hasattr(s, "cloud_database_backend")
    assert not hasattr(s, "node_mode")
    assert s.surrealdb_url.startswith("ws://127.0.0.1")
    assert s.backup_backend in ("local", "gdrive")


def test_local_surreal_manager_rejects_non_loopback_bind() -> None:
    with pytest.raises(ValueError, match="loopback"):
        LocalSurrealManager(LocalSurrealServerSpec(url="ws://0.0.0.0:8010/rpc", password="pw"))
    with pytest.raises(ValueError, match="loopback"):
        LocalSurrealManager(LocalSurrealServerSpec(url="wss://example.com/rpc", password="pw"))


def test_error_extraction_and_classification() -> None:
    raw_ok = {"result": [{"status": "OK", "result": [{"x": 1}]}]}
    assert _extract_error_messages(raw_ok) == []

    raw_top_err = {"error": "connection lost"}
    assert _extract_error_messages(raw_top_err) == ["connection lost"]

    raw_stmt_err = {
        "result": [
            {"status": "ERR", "result": "Database index uq_slug already contains 'alpha'"},
            {"status": "ERR", "result": "The query was not executed due to a failed transaction"},
        ]
    }
    errs = _extract_error_messages(raw_stmt_err)
    assert len(errs) == 2
    with pytest.raises(ConflictError):
        _raise_for_errors(errs)

    with pytest.raises(ConflictError):
        _raise_for_errors(["An error occurred: CONFLICT: projects:1 revision mismatch"])

    with pytest.raises(RuntimeError, match="SurrealDB error"):
        _raise_for_errors(["syntax error near token"])


def test_doc_id_and_checksum_normalization() -> None:
    assert _doc_id({"entity_id": "abc-123", "id": _FakeRecordID("projects", "other")}) == "abc-123"
    assert _doc_id({"id": _FakeRecordID("projects", "uuid-1")}) == "uuid-1"
    assert _doc_id({"id": "projects:⟨uuid-2⟩"}) == "uuid-2"
    assert _doc_id({"id": "plain-id"}) == "plain-id"

    src = {"entity_id": "1", "opt": None, "flag": False, "zero": 0, "meta": {"a": 1, "b": None}}
    dst = {
        "id": _FakeRecordID("t", "1"),
        "entity_id": "1",
        "flag": False,
        "zero": 0,
        "meta": {"a": 1},
    }
    assert _normalize_for_checksum(src) == _normalize_for_checksum(dst)
    assert canonical_table_checksum([("1", src)]) == canonical_table_checksum([("1", dst)])


def test_surreal_uow_rollback_clears_staged_writes() -> None:
    db = SurrealDatabase(SurrealConfig(url="ws://127.0.0.1:8010/rpc"))
    uow = SurrealUnitOfWork(db)
    with pytest.raises(RuntimeError, match="boom"), uow:
        uow.stage_create("projects", "p-1", {"entity_id": "p-1", "slug": "s"})
        uow.stage_merge("projects", "p-1", {"name": "updated"})
        assert uow.get_row("projects", "p-1") == {
            "entity_id": "p-1",
            "slug": "s",
            "name": "updated",
        }
        raise RuntimeError("boom")
    assert uow._statements == []
    assert uow._params == {}
    assert uow._overlay == {}


def test_surreal_requires_url() -> None:
    with pytest.raises(ValueError, match="ECB_SURREALDB_URL"):
        SurrealDatabase(SurrealConfig(url=""))


def test_sqlite_migrator_dry_run_never_touches_target(tmp_path: Path) -> None:
    db_file = tmp_path / "sample.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        "CREATE TABLE projects (id TEXT PRIMARY KEY, slug TEXT, name TEXT, description TEXT, "
        "repo_url TEXT, default_branch TEXT, metadata_json TEXT, revision INTEGER, "
        "is_archived INTEGER, schema_version TEXT, created_at TEXT, updated_at TEXT)"
    )
    conn.execute(
        "INSERT INTO projects VALUES ('p1','demo','Demo','','','main','{}',1,0,'1.0',"
        "'2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00')"
    )
    conn.commit()
    conn.close()

    class _BoomTarget:
        def query_rows(self, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError("dry_run must not query target DB")

        def query_checked(self, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError("dry_run must not write target DB")

        def execute_transaction(self, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError("dry_run must not execute transactions")

    report = migrate_sqlite_to_surrealdb(db_file, _BoomTarget(), dry_run=True)  # type: ignore[arg-type]
    assert report.ok is True
    by_table = {t.table: t for t in report.tables}
    assert by_table["projects"].source_count == 1
    assert by_table["projects"].destination_count == 0
    assert by_table["projects"].source_checksum != ""
