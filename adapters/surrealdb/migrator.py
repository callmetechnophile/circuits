"""Repeatable, read-only-source PostgreSQL (or SQLAlchemy DB) -> SurrealDB migration utility.

Preserves UUIDs, revisions, UTC timestamps, frozen decision contents, supersession
links, audit history, sync outbox/inbox event IDs, payload hashes, statuses, and
open conflicts. Supports `--dry-run`, idempotent re-runs, and canonical SHA-256
checksum verification. Never modifies or deletes the source database.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from adapters.persistence.orm import (
    AuditEventORM,
    ClientCredentialORM,
    ConflictORM,
    ContextRecordORM,
    DecisionORM,
    ExperimentORM,
    HandoffORM,
    ImplementationReportORM,
    ProjectMembershipORM,
    ProjectORM,
    SpecificationORM,
    SyncEventORM,
    SyncInboxORM,
    TestRunORM,
    WorkspaceORM,
)
from adapters.surrealdb.client import SurrealDatabase
from adapters.surrealdb.schema import apply_surrealdb_schema
from ecb.events import compute_payload_hash


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC).isoformat()
    return dt.astimezone(UTC).isoformat()


@dataclass(slots=True)
class TableMigrationStats:
    table: str
    source_count: int = 0
    migrated_count: int = 0
    skipped_existing: int = 0
    destination_count: int = 0
    source_checksum: str = ""
    destination_checksum: str = ""
    checksum_match: bool = True


@dataclass(slots=True)
class MigrationReport:
    dry_run: bool
    started_at: str
    finished_at: str = ""
    tables: list[TableMigrationStats] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors and all(t.checksum_match for t in self.tables)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "ok": self.ok,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "errors": self.errors,
            "tables": [
                {
                    "table": t.table,
                    "source_count": t.source_count,
                    "migrated_count": t.migrated_count,
                    "skipped_existing": t.skipped_existing,
                    "destination_count": t.destination_count,
                    "source_checksum": t.source_checksum,
                    "destination_checksum": t.destination_checksum,
                    "checksum_match": t.checksum_match,
                }
                for t in self.tables
            ],
        }


def _row_to_surreal_doc(table: str, row: Any) -> tuple[str, dict[str, Any]]:
    if table == "projects":
        return row.id, {
            "entity_id": row.id,
            "slug": row.slug,
            "name": row.name,
            "description": row.description,
            "repo_url": row.repo_url,
            "default_branch": row.default_branch,
            "metadata": dict(row.metadata_json or {}),
            "revision": row.revision,
            "is_archived": row.is_archived,
            "schema_version": row.schema_version,
            "created_at": _iso_utc(row.created_at),
            "updated_at": _iso_utc(row.updated_at),
        }
    if table == "workspaces":
        return row.id, {
            "entity_id": row.id,
            "project_id": row.project_id,
            "name": row.name,
            "local_path": row.local_path,
            "repo_identity": row.repo_identity,
            "host_label": row.host_label,
            "metadata": dict(row.metadata_json or {}),
            "is_active": row.is_active,
            "created_at": _iso_utc(row.created_at),
            "updated_at": _iso_utc(row.updated_at),
        }
    if table == "specifications":
        return row.id, {
            "entity_id": row.id,
            "project_id": row.project_id,
            "lineage_id": row.lineage_id,
            "key": row.key,
            "title": row.title,
            "body": row.body,
            "state": row.state,
            "revision": row.revision,
            "supersedes_id": row.supersedes_id,
            "superseded_by_id": row.superseded_by_id,
            "tags": list(row.tags or []),
            "metadata": dict(row.metadata_json or {}),
            "author_client_id": row.author_client_id,
            "origin": row.origin,
            "schema_version": row.schema_version,
            "created_at": _iso_utc(row.created_at),
            "updated_at": _iso_utc(row.updated_at),
        }
    if table == "decisions":
        return row.id, {
            "entity_id": row.id,
            "project_id": row.project_id,
            "lineage_id": row.lineage_id,
            "key": row.key,
            "title": row.title,
            "rationale": row.rationale,
            "consequences": row.consequences,
            "state": row.state,
            "revision": row.revision,
            "supersedes_id": row.supersedes_id,
            "superseded_by_id": row.superseded_by_id,
            "tags": list(row.tags or []),
            "metadata": dict(row.metadata_json or {}),
            "author_client_id": row.author_client_id,
            "origin": row.origin,
            "schema_version": row.schema_version,
            "created_at": _iso_utc(row.created_at),
            "updated_at": _iso_utc(row.updated_at),
        }
    if table == "context_records":
        return row.id, {
            "entity_id": row.id,
            "project_id": row.project_id,
            "lineage_id": row.lineage_id,
            "key": row.key,
            "title": row.title,
            "content": row.content,
            "category": row.category,
            "revision": row.revision,
            "is_latest": row.is_latest,
            "tags": list(row.tags or []),
            "metadata": dict(row.metadata_json or {}),
            "provenance_ref": row.provenance_ref,
            "author_client_id": row.author_client_id,
            "origin": row.origin,
            "schema_version": row.schema_version,
            "created_at": _iso_utc(row.created_at),
        }
    if table == "handoffs":
        return row.id, {
            "entity_id": row.id,
            "project_id": row.project_id,
            "title": row.title,
            "summary": row.summary,
            "status": row.status,
            "target_client": row.target_client,
            "spec_ids": list(row.spec_ids or []),
            "decision_ids": list(row.decision_ids or []),
            "acceptance_criteria": list(row.acceptance_criteria or []),
            "metadata": dict(row.metadata_json or {}),
            "revision": row.revision,
            "author_client_id": row.author_client_id,
            "origin": row.origin,
            "schema_version": row.schema_version,
            "created_at": _iso_utc(row.created_at),
            "updated_at": _iso_utc(row.updated_at),
        }
    if table == "implementation_reports":
        return row.id, {
            "entity_id": row.id,
            "project_id": row.project_id,
            "handoff_id": row.handoff_id,
            "title": row.title,
            "summary": row.summary,
            "commit_sha": row.commit_sha,
            "branch": row.branch,
            "changed_files": list(row.changed_files or []),
            "verification_summary": row.verification_summary,
            "known_limitations": list(row.known_limitations or []),
            "metadata": dict(row.metadata_json or {}),
            "revision": row.revision,
            "author_client_id": row.author_client_id,
            "origin": row.origin,
            "schema_version": row.schema_version,
            "created_at": _iso_utc(row.created_at),
        }
    if table == "test_runs":
        return row.id, {
            "entity_id": row.id,
            "project_id": row.project_id,
            "report_id": row.report_id,
            "suite_name": row.suite_name,
            "command": row.command,
            "status": row.status,
            "passed_count": row.passed_count,
            "failed_count": row.failed_count,
            "skipped_count": row.skipped_count,
            "duration_ms": row.duration_ms,
            "commit_sha": row.commit_sha,
            "output_excerpt": row.output_excerpt,
            "metadata": dict(row.metadata_json or {}),
            "author_client_id": row.author_client_id,
            "origin": row.origin,
            "schema_version": row.schema_version,
            "created_at": _iso_utc(row.created_at),
        }
    if table == "experiments":
        return row.id, {
            "entity_id": row.id,
            "project_id": row.project_id,
            "title": row.title,
            "hypothesis": row.hypothesis,
            "methodology": row.methodology,
            "parameters": dict(row.parameters or {}),
            "results": dict(row.results or {}),
            "evidence_kind": row.evidence_kind,
            "commit_sha": row.commit_sha,
            "metadata": dict(row.metadata_json or {}),
            "author_client_id": row.author_client_id,
            "origin": row.origin,
            "schema_version": row.schema_version,
            "created_at": _iso_utc(row.created_at),
        }
    if table == "sync_events":
        return row.event_id, {
            "event_id": row.event_id,
            "schema_version": row.schema_version,
            "project_id": row.project_id,
            "origin_client_id": row.origin_client_id,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "operation": row.operation,
            "entity_revision": row.entity_revision,
            "payload_hash": row.payload_hash,
            "payload": dict(row.payload or {}),
            "status": row.status,
            "retry_count": row.retry_count,
            "last_error": row.last_error,
            "next_retry_at": _iso_utc(row.next_retry_at),
            "acknowledged_at": _iso_utc(row.acknowledged_at),
            "created_at": _iso_utc(row.created_at),
        }
    if table == "sync_inbox":
        return row.event_id, {
            "event_id": row.event_id,
            "schema_version": row.schema_version,
            "project_id": row.project_id,
            "origin_client_id": row.origin_client_id,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "operation": row.operation,
            "entity_revision": row.entity_revision,
            "payload_hash": row.payload_hash,
            "status": row.status,
            "processed_at": _iso_utc(row.processed_at),
        }
    if table == "sync_conflicts":
        return row.id, {
            "entity_id": row.entity_id,
            "conflict_id": row.id,
            "project_id": row.project_id,
            "entity_type": row.entity_type,
            "local_event_id": row.local_event_id,
            "local_revision": row.local_revision,
            "remote_revision": row.remote_revision,
            "reason": row.reason,
            "local_payload": dict(row.local_payload or {}),
            "remote_payload": dict(row.remote_payload or {}),
            "status": row.status,
            "resolution_note": row.resolution_note,
            "resolved_by_client_id": row.resolved_by_client_id,
            "resolved_at": _iso_utc(row.resolved_at),
            "created_at": _iso_utc(row.created_at),
        }
    if table == "audit_events":
        return row.id, {
            "entity_id": row.entity_id,
            "audit_id": row.id,
            "project_id": row.project_id,
            "actor_client_id": row.actor_client_id,
            "origin": row.origin,
            "entity_type": row.entity_type,
            "operation": row.operation,
            "entity_revision": row.entity_revision,
            "provenance": dict(row.provenance or {}),
            "created_at": _iso_utc(row.created_at),
        }
    if table == "client_credentials":
        return row.id, {
            "entity_id": row.id,
            "client_id": row.client_id,
            "label": row.label,
            "key_prefix": row.key_prefix,
            "key_hash": row.key_hash,
            "is_admin": row.is_admin,
            "is_revoked": row.is_revoked,
            "revoked_at": _iso_utc(row.revoked_at),
            "created_at": _iso_utc(row.created_at),
            "last_used_at": _iso_utc(row.last_used_at),
        }
    if table == "project_memberships":
        return row.id, {
            "entity_id": row.id,
            "project_id": row.project_id,
            "client_id": row.client_id,
            "role": row.role,
            "created_at": _iso_utc(row.created_at),
        }
    raise ValueError(f"Unsupported migration table: {table}")


_TABLE_ORMS: tuple[tuple[str, type[Any]], ...] = (
    ("projects", ProjectORM),
    ("workspaces", WorkspaceORM),
    ("specifications", SpecificationORM),
    ("decisions", DecisionORM),
    ("context_records", ContextRecordORM),
    ("handoffs", HandoffORM),
    ("implementation_reports", ImplementationReportORM),
    ("test_runs", TestRunORM),
    ("experiments", ExperimentORM),
    ("sync_events", SyncEventORM),
    ("sync_inbox", SyncInboxORM),
    ("sync_conflicts", ConflictORM),
    ("audit_events", AuditEventORM),
    ("client_credentials", ClientCredentialORM),
    ("project_memberships", ProjectMembershipORM),
)


def _normalize_for_checksum(value: Any) -> Any:
    """Normalize dicts/lists for cross-DB checksum comparison.

    SurrealDB stores Python None as NONE and omits those keys on readback,
    so recursive None-stripping ensures canonical parity with SQLite/PostgreSQL.
    """
    if isinstance(value, dict):
        return {
            str(k): _normalize_for_checksum(v)
            for k, v in value.items()
            if k != "id" and v is not None
        }
    if isinstance(value, list):
        return [_normalize_for_checksum(item) for item in value]
    return value


def _canonical_table_checksum(docs: list[tuple[str, dict[str, Any]]]) -> str:
    ordered = {key: _normalize_for_checksum(doc) for key, doc in sorted(docs, key=lambda x: x[0])}
    return compute_payload_hash(ordered)


def migrate_sqlalchemy_to_surrealdb(
    source_engine: Engine,
    target_db: SurrealDatabase,
    *,
    dry_run: bool = True,
) -> MigrationReport:
    """Copy all 15 ECB tables from a read-only SQLAlchemy source to SurrealDB idempotently."""
    report = MigrationReport(dry_run=dry_run, started_at=datetime.now(UTC).isoformat())
    if not dry_run:
        apply_surrealdb_schema(target_db)

    with source_engine.connect() as conn:
        # Check source connectivity read-only
        conn.execute(text("SELECT 1"))
        with Session(bind=conn) as session:
            for table, orm_cls in _TABLE_ORMS:
                stats = TableMigrationStats(table=table)
                rows: Sequence[Any] = session.execute(select(orm_cls)).scalars().all()
                source_docs = [_row_to_surreal_doc(table, r) for r in rows]
                stats.source_count = len(source_docs)
                stats.source_checksum = _canonical_table_checksum(source_docs)

                if dry_run:
                    stats.destination_count = 0
                    stats.destination_checksum = ""
                    stats.checksum_match = True
                    report.tables.append(stats)
                    continue

                # Resumable, idempotent upsert preserving exact IDs
                dest_docs: list[tuple[str, dict[str, Any]]] = []
                for key, doc in source_docs:
                    rid = SurrealDatabase.record_id(table, key)
                    existing = target_db.query_rows("SELECT * FROM ONLY $rid;", {"rid": rid})
                    if existing:
                        stats.skipped_existing += 1
                    else:
                        target_db.execute_transaction(
                            ["CREATE $rid CONTENT $doc;"], {"rid": rid, "doc": doc}
                        )
                        stats.migrated_count += 1
                    verified = target_db.query_rows("SELECT * FROM ONLY $rid;", {"rid": rid})
                    if verified:
                        dest_docs.append((key, verified[0]))

                stats.destination_count = len(dest_docs)
                stats.destination_checksum = _canonical_table_checksum(dest_docs)
                stats.checksum_match = (
                    stats.source_count == stats.destination_count
                    and stats.source_checksum == stats.destination_checksum
                )
                if not stats.checksum_match:
                    report.errors.append(
                        f"Checksum mismatch on table '{table}': "
                        f"src={stats.source_count}/{stats.source_checksum[:12]} "
                        f"dst={stats.destination_count}/{stats.destination_checksum[:12]}"
                    )
                report.tables.append(stats)

    report.finished_at = datetime.now(UTC).isoformat()
    return report
