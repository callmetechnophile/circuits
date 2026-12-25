"""Atomic multi-statement Unit of Work for SurrealDB 2.x."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from adapters.surrealdb.client import SurrealDatabase
from adapters.surrealdb.repositories import (
    SurrealAuditRepository,
    SurrealConflictRepository,
    SurrealContextRepository,
    SurrealCredentialRepository,
    SurrealDecisionRepository,
    SurrealExperimentRepository,
    SurrealHandoffRepository,
    SurrealImplementationReportRepository,
    SurrealMembershipRepository,
    SurrealProjectRepository,
    SurrealSpecificationRepository,
    SurrealSyncEventRepository,
    SurrealTestRunRepository,
    SurrealWorkspaceRepository,
)


class SurrealUnitOfWork:
    """Stages writes locally and commits them atomically in one BEGIN/COMMIT transaction."""

    def __init__(self, db: SurrealDatabase) -> None:
        self.db = db
        self._statements: list[str] = []
        self._params: dict[str, Any] = {}
        self._overlay: dict[tuple[str, str], dict[str, Any]] = {}
        self._seq = 0
        self._committed = False

    def __enter__(self) -> SurrealUnitOfWork:
        self._statements = []
        self._params = {}
        self._overlay = {}
        self._seq = 0
        self._committed = False
        self.projects = SurrealProjectRepository(self)
        self.workspaces = SurrealWorkspaceRepository(self)
        self.specifications = SurrealSpecificationRepository(self)
        self.decisions = SurrealDecisionRepository(self)
        self.context = SurrealContextRepository(self)
        self.handoffs = SurrealHandoffRepository(self)
        self.reports = SurrealImplementationReportRepository(self)
        self.test_runs = SurrealTestRunRepository(self)
        self.experiments = SurrealExperimentRepository(self)
        self.audit = SurrealAuditRepository(self)
        self.sync_events = SurrealSyncEventRepository(self)
        self.conflicts = SurrealConflictRepository(self)
        self.credentials = SurrealCredentialRepository(self)
        self.memberships = SurrealMembershipRepository(self)
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if exc_type is not None or not self._committed:
            self.rollback()

    def _next_idx(self) -> int:
        self._seq += 1
        return self._seq

    def stage_create(self, table: str, key: str, doc: dict[str, Any]) -> None:
        idx = self._next_idx()
        self._params[f"rid_{idx}"] = SurrealDatabase.record_id(table, key)
        self._params[f"doc_{idx}"] = dict(doc)
        self._statements.append(f"CREATE $rid_{idx} CONTENT $doc_{idx};")
        self._overlay[(table, key)] = dict(doc)

    def stage_merge(self, table: str, key: str, patch: dict[str, Any]) -> None:
        idx = self._next_idx()
        self._params[f"rid_{idx}"] = SurrealDatabase.record_id(table, key)
        self._params[f"patch_{idx}"] = dict(patch)
        self._statements.append(f"UPDATE $rid_{idx} MERGE $patch_{idx};")
        existing = self._overlay.get((table, key))
        if existing is not None:
            merged = dict(existing)
            merged.update(patch)
            self._overlay[(table, key)] = merged

    def stage_revision_update(
        self, table: str, key: str, expected_revision: int, patch: dict[str, Any]
    ) -> None:
        idx = self._next_idx()
        self._params[f"rid_{idx}"] = SurrealDatabase.record_id(table, key)
        self._params[f"exp_{idx}"] = expected_revision
        self._params[f"patch_{idx}"] = dict(patch)
        self._statements.append(
            f"IF (SELECT VALUE revision FROM ONLY $rid_{idx}) != $exp_{idx} "
            f"{{ THROW 'CONFLICT: {table}:{key} revision mismatch (expected ' + "
            f"string::concat($exp_{idx}) + ')'; }};\n"
            f"UPDATE $rid_{idx} MERGE $patch_{idx};"
        )
        existing = self._overlay.get((table, key))
        if existing is not None:
            merged = dict(existing)
            merged.update(patch)
            self._overlay[(table, key)] = merged

    def get_row(self, table: str, key: str) -> dict[str, Any] | None:
        if (table, key) in self._overlay:
            return dict(self._overlay[(table, key)])
        rid = SurrealDatabase.record_id(table, key)
        rows = self.db.query_rows("SELECT * FROM ONLY $rid;", {"rid": rid})
        return rows[0] if rows else None

    def commit(self) -> None:
        if not self._statements:
            self._committed = True
            return
        self.db.execute_transaction(self._statements, self._params)
        self._statements.clear()
        self._params.clear()
        self._overlay.clear()
        self._committed = True

    def rollback(self) -> None:
        self._statements.clear()
        self._params.clear()
        self._overlay.clear()


def make_surreal_uow_factory(db: SurrealDatabase) -> Callable[[], SurrealUnitOfWork]:
    def _factory() -> SurrealUnitOfWork:
        return SurrealUnitOfWork(db)

    return _factory
