# ECB Hybrid Offline Synchronization

## Event Envelope Contract

Every mutation recorded in `sync_events` produces a versioned `EventEnvelope` (`contracts/schemas.py`):
- `event_id` (UUID4 primary key / idempotency key)
- `schema_version` (`"1.0"`)
- `project_id`, `origin_client_id`
- `entity_type`, `entity_id`, `operation`, `entity_revision`
- `created_at` (UTC ISO-8601)
- `payload_hash` (SHA-256 of canonical JSON payload)
- `payload`

## Transactional Outbox / Inbox Flow

1. **Local write (offline-safe):** Application services write the entity row, `audit_events` row, and `sync_events` (`PENDING`) row atomically inside a single SQLite `UnitOfWork` transaction.
2. **Delivery & retry:** `LocalSyncWorker` drains `PENDING`/`RETRYING` events via `SyncTransport` (`HttpCloudTransport` or `InProcessCloudTransport`).
   - Transient failures increment `retry_count` with bounded exponential backoff (`min(base * 2**(attempt-1), max_backoff)`).
   - Exceeding `max_retries` transitions the event to `DEAD_LETTER` without dropping it.
3. **Cloud ingestion:** `CloudInboxProcessor.ingest()` verifies caller authorization and `payload_hash`, checks `sync_inbox` by `event_id` for idempotency, applies the per-entity conflict policy, and writes `sync_inbox` atomically with the entity update (or `sync_conflicts` row).

## Per-Entity Conflict Policy

| Entity Category | Policy |
|---|---|
| `implementation_report`, `test_run`, `experiment` | Append-only — coexist safely without conflict. |
| `specification`, `decision` | **Never last-write-wins.** Frozen/immutable records cannot be overwritten; divergent edits create an `OPEN` row in `sync_conflicts` preserving both payloads. |
| `project`, `handoff`, `context_record` | Revision-aware — divergent concurrent revision creates a conflict; skipped revision returns `OUT_OF_ORDER` for safe retry. |

## Backup, Restore, Resync & Conflict Inspection

### SQLite Backup & Restore (Local Node)

```powershell
# Safe online backup using Python sqlite3 backup API (captures WAL cleanly)
.\.venv\Scripts\python.exe -c "import sqlite3; s=sqlite3.connect('.ecb/ecb_local.db'); d=sqlite3.connect('.ecb/ecb_local.backup.db'); s.backup(d); d.close(); s.close()"
```

To restore, stop any running ECB MCP/API process, verify the backup passes `PRAGMA integrity_check`, copy it over `.ecb/ecb_local.db` (removing stale `-wal`/`-shm` files), and restart.

### Cloud Backend Compatibility (SurrealDB & PostgreSQL)

- `CloudInboxProcessor` accesses the idempotency ledger exclusively through `SyncEventRepository.has_inbox_event()` and `record_inbox_event()` (zero direct SQLAlchemy ORM calls).
- On **SurrealDB**, inbox lookup, conflict creation, entity mutation, audit append, and inbox insert commit atomically inside one `BEGIN TRANSACTION; ...; COMMIT TRANSACTION;` block protected by the unique index `uq_sync_inbox_event_id`.
- On **PostgreSQL** (legacy/rollback), the same guarantees execute inside a single SQLAlchemy transaction protected by the `sync_inbox.event_id` primary key.

### SurrealDB Backup & Restore (Cloud Node)

> **Important (SurrealDB 2.7.0):** Always pass an explicit **file path** to `surreal export` and `surreal import`. Passing `-` to `surreal export` under `podman exec` / merged stdout+stderr can append ANSI `INFO` log lines to the end of the `.surql` file and break `surreal import`.

```bash
surreal export --endpoint "$ECB_SURREALDB_URL" --user "$ECB_SURREALDB_USERNAME" --pass "$ECB_SURREALDB_PASSWORD" \
  --ns "$ECB_SURREALDB_NAMESPACE" --db "$ECB_SURREALDB_DATABASE" /data/ecb_cloud_backup.surql
surreal import --endpoint "$ECB_SURREALDB_URL" --user "$ECB_SURREALDB_USERNAME" --pass "$ECB_SURREALDB_PASSWORD" \
  --ns "$ECB_SURREALDB_NAMESPACE" --db "$ECB_SURREALDB_DATABASE" /data/ecb_cloud_backup.surql
```

### PostgreSQL Backup & Restore (Legacy / Rollback Cloud Node)

```bash
pg_dump --format=custom --file=ecb_cloud_backup.dump "$ECB_DATABASE_URL"
pg_restore --clean --if-exists --dbname="$ECB_DATABASE_URL" ecb_cloud_backup.dump
```

### Conflict Inspection & Resync

- Inspect sync queue & failures: `sync_status` MCP tool or `GET /api/v1/sync/status`.
- List preserved conflicts: `conflict_list(project_id=...)` or `GET /api/v1/conflicts?project_id=...`.
- Resolve conflict (with audit trail): `conflict_resolve(conflict_id=..., resolution_note=...)` or `POST /api/v1/conflicts/{id}/resolve`.
- Trigger resync after connectivity returns: `POST /api/v1/sync/trigger` or `LocalSyncWorker.run_once(transport, ignore_backoff=True)`.
