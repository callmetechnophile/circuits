"""Unit tests for SurrealDB adapter helpers, config, redaction, and dry-run migration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from adapters.surrealdb.client import (
    SurrealConfig,
    SurrealDatabase,
    _extract_error_messages,
    _raise_for_errors,
)
from adapters.surrealdb.migrator import (
    _canonical_table_checksum,
    _normalize_for_checksum,
    migrate_sqlalchemy_to_surrealdb,
)
from adapters.surrealdb.repositories import _doc_id
from adapters.surrealdb.uow import SurrealUnitOfWork
from ecb.config import Settings
from ecb.domain.enums import RecordState, Role
from ecb.domain.exceptions import ConflictError
from ecb.domain.models import (
    ContextRecordCreate,
    DecisionCreate,
    DecisionTransition,
    ProjectCreate,
    SpecificationCreate,
)
from ecb.security.context import CallerContext
from ecb.services.container import build_container


@dataclass
class _FakeRecordID:
    table_name: str
    record_id: str


def test_surreal_config_redacts_password_in_repr() -> None:
    cfg = SurrealConfig(
        url="ws://127.0.0.1:8009/rpc",
        namespace="ecb_ns",
        database="ecb_db",
        username="root",
        password="super-secret-password-value",
    )
    rendered = repr(cfg)
    assert "super-secret-password-value" not in rendered
    assert "[REDACTED]" in rendered
    assert "ecb_ns" in rendered


def test_settings_backend_selection() -> None:
    s_local = Settings(node_mode="local", database_url="sqlite:///./.ecb/x.db")
    assert s_local.is_sqlite is True
    assert s_local.is_postgres is False
    assert s_local.is_surrealdb is False

    s_pg = Settings(
        node_mode="cloud",
        cloud_database_backend="postgresql",
        database_url="postgresql+psycopg://u:p@localhost:5432/db",
    )
    assert s_pg.is_postgres is True
    assert s_pg.is_surrealdb is False

    s_surreal = Settings(
        node_mode="cloud",
        cloud_database_backend="surrealdb",
        database_url="sqlite:///./.ecb/unused.db",
        surrealdb_url="ws://127.0.0.1:8009/rpc",
    )
    assert s_surreal.is_surrealdb is True
    assert s_surreal.is_sqlite is False
    assert s_surreal.is_postgres is False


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

    src = {
        "entity_id": "1",
        "opt": None,
        "flag": False,
        "zero": 0,
        "zero_f": 0.0,
        "empty": "",
        "meta": {"a": 1, "b": None},
    }
    dst = {
        "id": _FakeRecordID("t", "1"),
        "entity_id": "1",
        "flag": False,
        "zero": 0,
        "zero_f": 0.0,
        "empty": "",
        "meta": {"a": 1},
    }
    assert _normalize_for_checksum(src) == _normalize_for_checksum(dst)
    assert _canonical_table_checksum([("1", src)]) == _canonical_table_checksum([("1", dst)])


def test_surreal_uow_rollback_clears_staged_writes() -> None:
    db = SurrealDatabase(SurrealConfig(url="ws://127.0.0.1:8009/rpc"))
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


def test_migrator_dry_run_never_touches_target(
    sqlite_url: str, admin_caller: CallerContext
) -> None:
    container = build_container(Settings(database_url=sqlite_url, node_mode="local"))
    try:
        p = container.projects.register(admin_caller, ProjectCreate(slug="dry", name="Dry Run"))
        container.specs.create(
            admin_caller,
            SpecificationCreate(project_id=p.id, key="SPEC-1", title="Spec", body="Requirement"),
        )
        d = container.decisions.create(
            admin_caller,
            DecisionCreate(project_id=p.id, key="ADR-1", title="Dec", rationale="Reason"),
        )
        container.decisions.transition(
            admin_caller,
            d.id,
            DecisionTransition(expected_revision=1, target_state=RecordState.PROPOSED),
        )
        container.context.publish(
            admin_caller,
            ContextRecordCreate(project_id=p.id, key="k", title="Title", content="Body"),
        )
        container.auth.issue_credential(
            admin_caller, client_id="c1", label="Client 1", is_admin=False
        )
        container.auth.grant_membership(
            admin_caller, project_id=p.id, client_id="c1", role=Role.AGENT
        )

        class _BoomTarget:
            def query_rows(self, *args: Any, **kwargs: Any) -> Any:
                raise AssertionError("dry_run must not query target DB")

            def query_checked(self, *args: Any, **kwargs: Any) -> Any:
                raise AssertionError("dry_run must not write target DB")

            def execute_transaction(self, *args: Any, **kwargs: Any) -> Any:
                raise AssertionError("dry_run must not execute transactions")

        assert container.engine is not None
        report = migrate_sqlalchemy_to_surrealdb(
            container.engine,
            _BoomTarget(),  # type: ignore[arg-type]
            dry_run=True,
        )
        assert report.ok is True
        assert report.dry_run is True
        by_table = {t.table: t for t in report.tables}
        assert len(by_table) == 15
        assert by_table["projects"].source_count == 1
        assert by_table["specifications"].source_count == 1
        assert by_table["decisions"].source_count == 1
        assert by_table["context_records"].source_count == 1
        assert by_table["client_credentials"].source_count == 1
        assert by_table["project_memberships"].source_count == 2  # creator + c1
        assert by_table["projects"].destination_count == 0
        assert by_table["projects"].source_checksum != ""
    finally:
        container.close()
