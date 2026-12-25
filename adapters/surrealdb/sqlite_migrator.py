"""Stdlib-only read-only SQLite -> local SurrealDB migration utility.

Zero SQLAlchemy/Alembic dependency. Preserves UUIDs, revisions, UTC timestamps,
relationships, decision states, supersession links, audit history, context
records, and historical sync events. Never modifies the SQLite source database.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from adapters.surrealdb.client import SurrealDatabase
from adapters.surrealdb.schema import ECB_TABLES, apply_surrealdb_schema
from ecb.events import compute_payload_hash


def _iso_utc(raw: Any) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return text
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC).isoformat()
    return dt.astimezone(UTC).isoformat()


def _parse_json(raw: Any, default: Any) -> Any:
    if raw is None:
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(str(raw))
    except Exception:
        return default


def _normalize_for_checksum(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(k): _normalize_for_checksum(v)
            for k, v in value.items()
            if k != "id" and v is not None
        }
    if isinstance(value, list):
        return [_normalize_for_checksum(item) for item in value]
    return value


def canonical_table_checksum(docs: list[tuple[str, dict[str, Any]]]) -> str:
    ordered = {key: _normalize_for_checksum(doc) for key, doc in sorted(docs, key=lambda x: x[0])}
    return compute_payload_hash(ordered)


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


def _sqlite_row_to_doc(table: str, row: sqlite3.Row) -> tuple[str, dict[str, Any]]:
    r = dict(row)
    if table == "projects":
        return str(r["id"]), {
            "entity_id": str(r["id"]),
            "slug": r["slug"],
            "name": r["name"],
            "description": r.get("description") or "",
            "repo_url": r.get("repo_url"),
            "default_branch": r.get("default_branch") or "main",
            "metadata": _parse_json(r.get("metadata_json"), {}),
            "revision": int(r["revision"]),
            "is_archived": bool(r["is_archived"]),
            "schema_version": r.get("schema_version") or "1.0",
            "created_at": _iso_utc(r["created_at"]),
            "updated_at": _iso_utc(r["updated_at"]),
        }
    if table == "workspaces":
        return str(r["id"]), {
            "entity_id": str(r["id"]),
            "project_id": r["project_id"],
            "name": r["name"],
            "local_path": r["local_path"],
            "repo_identity": r.get("repo_identity"),
            "host_label": r.get("host_label") or "local",
            "metadata": _parse_json(r.get("metadata_json"), {}),
            "is_active": bool(r["is_active"]),
            "created_at": _iso_utc(r["created_at"]),
            "updated_at": _iso_utc(r["updated_at"]),
        }
    if table == "specifications":
        return str(r["id"]), {
            "entity_id": str(r["id"]),
            "project_id": r["project_id"],
            "lineage_id": r["lineage_id"],
            "key": r["key"],
            "title": r["title"],
            "body": r["body"],
            "state": r["state"],
            "revision": int(r["revision"]),
            "supersedes_id": r.get("supersedes_id"),
            "superseded_by_id": r.get("superseded_by_id"),
            "tags": _parse_json(r.get("tags"), []),
            "metadata": _parse_json(r.get("metadata_json"), {}),
            "author_client_id": r["author_client_id"],
            "origin": r.get("origin") or "local",
            "schema_version": r.get("schema_version") or "1.0",
            "created_at": _iso_utc(r["created_at"]),
            "updated_at": _iso_utc(r["updated_at"]),
        }
    if table == "decisions":
        return str(r["id"]), {
            "entity_id": str(r["id"]),
            "project_id": r["project_id"],
            "lineage_id": r["lineage_id"],
            "key": r["key"],
            "title": r["title"],
            "rationale": r["rationale"],
            "consequences": r.get("consequences") or "",
            "state": r["state"],
            "revision": int(r["revision"]),
            "supersedes_id": r.get("supersedes_id"),
            "superseded_by_id": r.get("superseded_by_id"),
            "tags": _parse_json(r.get("tags"), []),
            "metadata": _parse_json(r.get("metadata_json"), {}),
            "author_client_id": r["author_client_id"],
            "origin": r.get("origin") or "local",
            "schema_version": r.get("schema_version") or "1.0",
            "created_at": _iso_utc(r["created_at"]),
            "updated_at": _iso_utc(r["updated_at"]),
        }
    if table == "context_records":
        return str(r["id"]), {
            "entity_id": str(r["id"]),
            "project_id": r["project_id"],
            "lineage_id": r["lineage_id"],
            "key": r["key"],
            "title": r["title"],
            "content": r["content"],
            "category": r.get("category") or "note",
            "revision": int(r["revision"]),
            "is_latest": bool(r["is_latest"]),
            "tags": _parse_json(r.get("tags"), []),
            "metadata": _parse_json(r.get("metadata_json"), {}),
            "provenance_ref": r.get("provenance_ref"),
            "author_client_id": r["author_client_id"],
            "origin": r.get("origin") or "local",
            "schema_version": r.get("schema_version") or "1.0",
            "created_at": _iso_utc(r["created_at"]),
        }
    if table == "handoffs":
        return str(r["id"]), {
            "entity_id": str(r["id"]),
            "project_id": r["project_id"],
            "title": r["title"],
            "summary": r["summary"],
            "status": r["status"],
            "target_client": r.get("target_client") or "antigravity",
            "spec_ids": _parse_json(r.get("spec_ids"), []),
            "decision_ids": _parse_json(r.get("decision_ids"), []),
            "acceptance_criteria": _parse_json(r.get("acceptance_criteria"), []),
            "metadata": _parse_json(r.get("metadata_json"), {}),
            "revision": int(r["revision"]),
            "author_client_id": r["author_client_id"],
            "origin": r.get("origin") or "local",
            "schema_version": r.get("schema_version") or "1.0",
            "created_at": _iso_utc(r["created_at"]),
            "updated_at": _iso_utc(r["updated_at"]),
        }
    if table == "implementation_reports":
        return str(r["id"]), {
            "entity_id": str(r["id"]),
            "project_id": r["project_id"],
            "handoff_id": r.get("handoff_id"),
            "title": r["title"],
            "summary": r["summary"],
            "commit_sha": r.get("commit_sha"),
            "branch": r.get("branch"),
            "changed_files": _parse_json(r.get("changed_files"), []),
            "verification_summary": r.get("verification_summary") or "",
            "known_limitations": _parse_json(r.get("known_limitations"), []),
            "metadata": _parse_json(r.get("metadata_json"), {}),
            "revision": int(r.get("revision", 1)),
            "author_client_id": r["author_client_id"],
            "origin": r.get("origin") or "local",
            "schema_version": r.get("schema_version") or "1.0",
            "created_at": _iso_utc(r["created_at"]),
        }
    if table == "test_runs":
        return str(r["id"]), {
            "entity_id": str(r["id"]),
            "project_id": r["project_id"],
            "report_id": r.get("report_id"),
            "suite_name": r["suite_name"],
            "command": r["command"],
            "status": r["status"],
            "passed_count": int(r.get("passed_count", 0)),
            "failed_count": int(r.get("failed_count", 0)),
            "skipped_count": int(r.get("skipped_count", 0)),
            "duration_ms": float(r.get("duration_ms", 0.0)),
            "commit_sha": r.get("commit_sha"),
            "output_excerpt": r.get("output_excerpt") or "",
            "metadata": _parse_json(r.get("metadata_json"), {}),
            "author_client_id": r["author_client_id"],
            "origin": r.get("origin") or "local",
            "schema_version": r.get("schema_version") or "1.0",
            "created_at": _iso_utc(r["created_at"]),
        }
    if table == "experiments":
        return str(r["id"]), {
            "entity_id": str(r["id"]),
            "project_id": r["project_id"],
            "title": r["title"],
            "hypothesis": r["hypothesis"],
            "methodology": r.get("methodology") or "",
            "parameters": _parse_json(r.get("parameters"), {}),
            "results": _parse_json(r.get("results"), {}),
            "evidence_kind": r.get("evidence_kind") or "simulated",
            "commit_sha": r.get("commit_sha"),
            "metadata": _parse_json(r.get("metadata_json"), {}),
            "author_client_id": r["author_client_id"],
            "origin": r.get("origin") or "local",
            "schema_version": r.get("schema_version") or "1.0",
            "created_at": _iso_utc(r["created_at"]),
        }
    if table == "sync_events":
        return str(r["event_id"]), {
            "event_id": str(r["event_id"]),
            "schema_version": r.get("schema_version") or "1.0",
            "project_id": r["project_id"],
            "origin_client_id": r["origin_client_id"],
            "entity_type": r["entity_type"],
            "entity_id": r["entity_id"],
            "operation": r["operation"],
            "entity_revision": int(r["entity_revision"]),
            "payload_hash": r["payload_hash"],
            "payload": _parse_json(r.get("payload"), {}),
            "status": r["status"],
            "retry_count": int(r.get("retry_count", 0)),
            "last_error": r.get("last_error"),
            "next_retry_at": _iso_utc(r.get("next_retry_at")),
            "acknowledged_at": _iso_utc(r.get("acknowledged_at")),
            "created_at": _iso_utc(r["created_at"]),
        }
    if table == "sync_inbox":
        return str(r["event_id"]), {
            "event_id": str(r["event_id"]),
            "schema_version": r.get("schema_version") or "1.0",
            "project_id": r["project_id"],
            "origin_client_id": r["origin_client_id"],
            "entity_type": r["entity_type"],
            "entity_id": r["entity_id"],
            "operation": r["operation"],
            "entity_revision": int(r["entity_revision"]),
            "payload_hash": r["payload_hash"],
            "status": r["status"],
            "processed_at": _iso_utc(r["processed_at"]),
        }
    if table == "sync_conflicts":
        return str(r["id"]), {
            "entity_id": r["entity_id"],
            "conflict_id": str(r["id"]),
            "project_id": r["project_id"],
            "entity_type": r["entity_type"],
            "local_event_id": r.get("local_event_id"),
            "local_revision": int(r["local_revision"])
            if r.get("local_revision") is not None
            else None,
            "remote_revision": int(r["remote_revision"])
            if r.get("remote_revision") is not None
            else None,
            "reason": r["reason"],
            "local_payload": _parse_json(r.get("local_payload"), {}),
            "remote_payload": _parse_json(r.get("remote_payload"), {}),
            "status": r["status"],
            "resolution_note": r.get("resolution_note"),
            "resolved_by_client_id": r.get("resolved_by_client_id"),
            "resolved_at": _iso_utc(r.get("resolved_at")),
            "created_at": _iso_utc(r["created_at"]),
        }
    if table == "audit_events":
        return str(r["id"]), {
            "entity_id": r["entity_id"],
            "audit_id": str(r["id"]),
            "project_id": r.get("project_id"),
            "actor_client_id": r["actor_client_id"],
            "origin": r["origin"],
            "entity_type": r["entity_type"],
            "operation": r["operation"],
            "entity_revision": int(r["entity_revision"])
            if r.get("entity_revision") is not None
            else None,
            "provenance": _parse_json(r.get("provenance"), {}),
            "created_at": _iso_utc(r["created_at"]),
        }
    if table == "client_credentials":
        return str(r["id"]), {
            "entity_id": str(r["id"]),
            "client_id": r["client_id"],
            "label": r["label"],
            "key_prefix": r["key_prefix"],
            "key_hash": r["key_hash"],
            "is_admin": bool(r["is_admin"]),
            "is_revoked": bool(r["is_revoked"]),
            "revoked_at": _iso_utc(r.get("revoked_at")),
            "created_at": _iso_utc(r["created_at"]),
            "last_used_at": _iso_utc(r.get("last_used_at")),
        }
    if table == "project_memberships":
        return str(r["id"]), {
            "entity_id": str(r["id"]),
            "project_id": r["project_id"],
            "client_id": r["client_id"],
            "role": r["role"],
            "created_at": _iso_utc(r["created_at"]),
        }
    raise ValueError(f"Unsupported table: {table}")


def migrate_sqlite_to_surrealdb(
    sqlite_path: Path,
    target_db: SurrealDatabase,
    *,
    dry_run: bool = True,
) -> MigrationReport:
    """Copy all ECB tables from a read-only SQLite file into SurrealDB idempotently."""
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"SQLite source file not found: {sqlite_path}")
    report = MigrationReport(dry_run=dry_run, started_at=datetime.now(UTC).isoformat())
    if not dry_run:
        apply_surrealdb_schema(target_db)

    uri = f"file:{sqlite_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        present_tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        for table in ECB_TABLES:
            stats = TableMigrationStats(table=table)
            if table not in present_tables:
                report.tables.append(stats)
                continue
            rows = conn.execute(f'SELECT * FROM "{table}"').fetchall()
            source_docs = [_sqlite_row_to_doc(table, row) for row in rows]
            stats.source_count = len(source_docs)
            stats.source_checksum = canonical_table_checksum(source_docs)
            if dry_run:
                report.tables.append(stats)
                continue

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
            stats.destination_checksum = canonical_table_checksum(dest_docs)
            stats.checksum_match = (
                stats.source_count == stats.destination_count
                and stats.source_checksum == stats.destination_checksum
            )
            if not stats.checksum_match:
                report.errors.append(
                    f"Checksum mismatch on '{table}': "
                    f"src={stats.source_count}/{stats.source_checksum[:12]} "
                    f"dst={stats.destination_count}/{stats.destination_checksum[:12]}"
                )
            report.tables.append(stats)
    finally:
        conn.close()

    report.finished_at = datetime.now(UTC).isoformat()
    return report
