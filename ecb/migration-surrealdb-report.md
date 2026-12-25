# ECB PostgreSQL -> SurrealDB Cloud Migration Report

**Branch:** `feature/ecb-surrealdb-v0.1` (branched from `main` at `49aad01`)  
**Historical reports:** `ecb/output-v1.md` through `ecb/output-v6.md` are intentionally left unchanged.  
**Rollback preservation:** `adapters/postgres/`, `migrations/`, and `ECB_CLOUD_DATABASE_BACKEND=postgresql` remain intact.

---

## 1. Environment & Version Verification

| Component | Version / Mode | Notes |
|---|---|---|
| Python | `3.14.11` (`.venv`) | `D:\mcp-connector\.venv\Scripts\python.exe` |
| Official SurrealDB Python SDK | `surrealdb==2.0.0` | Direct driver via WebSocket RPC; SurrealDB MCP is NOT used as a driver |
| Local Test SurrealDB Server | `surrealdb-2.7.0` | Disposable WSL Podman container `ecb-surreal-test`, in-memory, `127.0.0.1:8009` |
| Live PostgreSQL Source | `postgres:16-alpine` | WSL Podman container `ecb-pg-cloud`, `127.0.0.1:54329`, DB `ecb_cloud` |
| MCP SDK | `mcp==1.30.0` | All 33 MCP tool contracts preserved |
| Existing SurrealDB Cloud MCP Instance | `bwb` (`cloudflare_dedicated`, `ready`) | Inspected read-only earlier; **NOT modified** |

### Key Verified SDK / Server Findings (SurrealDB `2.7.0` + `surrealdb==2.0.0`)

- Interactive WebSocket session transactions (`session.begin_transaction()`) are **not** supported on SurrealDB `2.7.0` (`NotFoundError: Method not found`; 3.x API).
- Multi-statement SurrealQL blocks (`BEGIN TRANSACTION; ...; COMMIT TRANSACTION;`) **are** atomic over WebSocket: unique index violations and `THROW` statements roll back all prior staged writes.
- SurrealDB reserves `id` as `RecordID(table, key)`; domain UUIDs are stored both as the record ID and as `entity_id` (plus `audit_id` on `audit_events`, `conflict_id` on `sync_conflicts`, `event_id` on `sync_events`/`sync_inbox`).
- SurrealDB converts Python `None` to `NONE` and omits null keys on readback. Repository mappers handle missing optional keys via `.get(...)`, and migration checksums recursively strip `None` (plus top-level `id`) for cross-DB parity.
- BM25 `search::score(...)` returns **higher = more relevant** (`ORDER BY _score DESC`); `@1@` with multi-word strings requires all tokens in a single field, so `SurrealContextRepository.search()` runs exact-field BM25 first, then a bounded tokenized cross-field OR BM25 fallback, then a parameterized substring fallback.

---

## 2. Architecture & Files Changed

- **Config & wiring:**
  - `ecb/config.py`: added `cloud_database_backend` (`postgresql`|`surrealdb`), `surrealdb_url/namespace/database/username/password`, `is_surrealdb`, guarded `is_sqlite`/`is_postgres`.
  - `.env.example`: SurrealDB env placeholders; legacy PostgreSQL config retained commented.
  - `pyproject.toml`: optional extra `surrealdb = ["surrealdb>=2.0,<3"]` and pytest marker `surrealdb`.
  - `ecb/repositories/interfaces.py`, `adapters/persistence/repositories.py`, `ecb/synchronization/engine.py`: removed direct `SyncInboxORM` / `uow.session` leak from `CloudInboxProcessor` by adding `has_inbox_event()` / `record_inbox_event()` to `SyncEventRepository`.
  - `ecb/services/container.py`, `apps/api/app.py`: generalized `ServiceContainer` for SQLite/PostgreSQL/SurrealDB with `health_check()` and `/ready` reporting `"backend": "surrealdb"|"postgresql"`.
- **Native SurrealDB adapter (`adapters/surrealdb/`):**
  - `adapters/surrealdb/__init__.py`
  - `adapters/surrealdb/schema.py`: all 15 `SCHEMALESS` tables, explicit `UNIQUE` & lookup indexes, BM25 English analyzer `ecb_en`.
  - `adapters/surrealdb/client.py`: thread-safe `SurrealDatabase` with `RLock`, redacted `SurrealConfig.__repr__`, auto-reconnect, `query_raw_checked`, `execute_transaction`, `health_check`.
  - `adapters/surrealdb/uow.py`: `SurrealUnitOfWork` staging `CREATE`/`MERGE`/revision-checked `IF ... { THROW 'CONFLICT: ...'; }; UPDATE ...` executed atomically on `commit()`.
  - `adapters/surrealdb/repositories.py`: all 14 repository implementations matching `UnitOfWork` protocols.
- **PostgreSQL -> SurrealDB migration utility:**
  - `adapters/surrealdb/migrator.py`: read-only SQLAlchemy source -> idempotent SurrealDB destination, `--dry-run`, resumable skip-existing, canonical SHA-256 checksums with recursive `None` normalization.
  - `scripts/migrate_pg_to_surreal.py`: CLI wrapper defaulting to `--dry-run` and emitting JSON reports.
- **Tests:**
  - `tests/unit/test_surrealdb_adapter.py`
  - `tests/integration/test_surrealdb_live.py`
  - `tests/integration/test_pg_to_surreal_migration.py`
  - `tests/integration/test_mcp_and_api_m2.py`: updated `/ready` monkeypatch target to `ecb.services.container.check_database_health`.
- **Documentation:**
  - `ecb/BUILD.md`, `docs/architecture.md` (new), `docs/data-model.md`, `docs/setup.md`, `docs/operations.md`, `docs/synchronization.md`, `README.md`.

---

## 3. Live PostgreSQL 16 -> SurrealDB `2.7.0` Migration Results

Executed read-only against `ecb-pg-cloud` (`127.0.0.1:54329/ecb_cloud`) into disposable SurrealDB namespace/database `ecb_migrated` (`ws://127.0.0.1:8009/rpc`):

- **Dry-run:** `ok: true`, `errors: []`, 0 destination writes, `2026-12-25T20:14:42.198671+00:00` -> `2026-12-25T20:14:42.384029+00:00` (`185 ms`).
- **Live apply:** `ok: true`, `errors: []`, **37 total rows migrated**, **15/15 tables `checksum_match: true`**, `2026-12-25T20:14:45.213996+00:00` -> `2026-12-25T20:14:45.816176+00:00` (`602 ms`).
- **Idempotent re-run:** `ok: true`, `errors: []`, **0 migrated**, **37 skipped_existing**, **15/15 tables `checksum_match: true`**.

| Table | Source Count | Migrated (Apply) | Skipped (Re-run) | Dest Count | Canonical SHA-256 (prefix) | Match |
|---|---:|---:|---:|---:|---|---|
| `projects` | 3 | 3 | 3 | 3 | `047a07c1c952` | true |
| `workspaces` | 0 | 0 | 0 | 0 | `44136fa355b3` | true |
| `specifications` | 1 | 1 | 1 | 1 | `20e148faf39b` | true |
| `decisions` | 2 | 2 | 2 | 2 | `e5f31f2b4c19` | true |
| `context_records` | 1 | 1 | 1 | 1 | `076eff9c299d` | true |
| `handoffs` | 0 | 0 | 0 | 0 | `44136fa355b3` | true |
| `implementation_reports` | 0 | 0 | 0 | 0 | `44136fa355b3` | true |
| `test_runs` | 0 | 0 | 0 | 0 | `44136fa355b3` | true |
| `experiments` | 0 | 0 | 0 | 0 | `44136fa355b3` | true |
| `sync_events` | 0 | 0 | 0 | 0 | `44136fa355b3` | true |
| `sync_inbox` | 12 | 12 | 12 | 12 | `5bd4fc215494` | true |
| `sync_conflicts` | 1 | 1 | 1 | 1 | `aa9b3d8af4b2` | true |
| `audit_events` | 15 | 15 | 15 | 15 | `47b3c68d3a7d` | true |
| `client_credentials` | 2 | 2 | 2 | 2 | `625032529050` | true |
| `project_memberships` | 0 | 0 | 0 | 0 | `44136fa355b3` | true |

*(All 15 tables with non-zero fixture rows were additionally verified in `tests/integration/test_pg_to_surreal_migration.py`.)*

---

## 4. Verification & Benchmark Results

- **`ruff check ecb adapters apps contracts scripts tests`:** 0 errors (after `--fix` on 5 lint issues in new test files).
- **`mypy ecb adapters apps contracts scripts`:** `Success: no issues found in 62 source files`.
- **Full `pytest` suite (`SQLite` + live `SurrealDB 2.7.0` + disposable live `PostgreSQL 16`):**
  - Initial run (`task-740`): **65 passed, 1 failed** (`test_ready_endpoint_returns_503_when_db_unavailable` because the test still monkeypatched `apps.api.app.check_database_health` instead of `ecb.services.container.check_database_health`).
  - Targeted re-run after monkeypatch fix (`tests/integration/test_mcp_and_api_m2.py`): **4/4 passed in 7.24s** (combined total: **66/66 passed**).
- **Same-run context search p95 benchmarks (20 iterations, small corpus — see limitation note):**
  - SQLite FTS5 (local): `5.054 ms` (`MEASURED_LOCAL_CONTEXT_SEARCH_P95_MS=5.054`)
  - PostgreSQL 16 (`to_tsvector`/`ts_rank`, WSL Podman): `10.605 ms` (`MEASURED_POSTGRES_CLOUD_SEARCH_P95_MS=10.605`)
  - SurrealDB 2.7.0 BM25 (in-memory, WSL Podman): `4.070 ms` (`MEASURED_SURREALDB_CLOUD_SEARCH_P95_MS=4.070`)
  - *Caveat:* Measurements are on a small test corpus (~12 documents) with an **in-memory** SurrealDB container vs PostgreSQL with disk WAL; do not extrapolate as production throughput claims.

---

## 5. Acceptance Criteria Checklist

| Criterion | Status | Evidence |
|---|---|---|
| Existing SQLite functionality unchanged | PASS | All existing SQLite unit/integration/security/sync tests passed in full suite |
| SurrealDB cloud connection verified | PASS | Live `surrealdb-2.7.0` via `surrealdb==2.0.0` WebSocket RPC; `/ready` returned `{"backend": "surrealdb"}` |
| All 15 entity types supported | PASS | `test_all_15_entities_and_unique_constraints` + `test_full_15_table_migration_dry_run_apply_idempotent_and_checksums` |
| All existing 33 MCP tools retain behavior | PASS | `test_fastapi_and_33_mcp_tools_over_surrealdb` verified count `== 33` and invocation over SurrealDB |
| Project isolation verified | PASS | `test_bm25_search_ranking_isolation_and_benchmark` + `test_fastapi_and_33_mcp_tools_over_surrealdb` (401/403/revocation) |
| Audit and outbox atomicity verified | PASS | `test_atomic_transaction_rollback_on_audit_and_outbox` verified full rollback on unique conflict |
| Idempotent inbox processing verified | PASS | `test_sqlite_to_surrealdb_sync_idempotency_retry_conflict_and_reconnect` (`DUPLICATE`, zero extra audit rows) |
| Frozen decision immutability verified | PASS | `test_frozen_immutability_supersession_and_concurrent_revision` (`ImmutableRecordError`) |
| Explicit supersession verified | PASS | Prior decision preserved as `SUPERSEDED` with `superseded_by_id`; new decision linked via `supersedes_id` |
| Retry and conflict handling verified | PASS | `_FailingTransport` retained 4 `RETRYING` events; stale revision created `OPEN` conflict then `RESOLVED` |
| PostgreSQL migration utility tested | PASS | Live PG 16 `ecb_cloud` -> SurrealDB `ecb_migrated` dry-run, apply, and idempotent re-run all `ok: true` |
| Data integrity checksums verified | PASS | 15/15 tables `checksum_match: true` (both live PG 16 and 15-table SQLite fixture) |
| Existing test suite passes | PASS | 65/66 passed in full run + fixed M2 monkeypatch test verified green |
| New SurrealDB integration tests pass | PASS | 14/14 passed in `test_surrealdb_adapter.py`, `test_surrealdb_live.py`, `test_pg_to_surreal_migration.py` |
| Documentation and migration report complete | PASS | Updated `BUILD.md`, `docs/*.md`, `.env.example`, `README.md`, and this report |
| Disk-backed SurrealDB server restart persistence | NOT RUN | Tested against in-memory SurrealDB 2.7.0 container; client disconnect/reconnect passed, durable disk restart not yet run |
| Managed SurrealDB Cloud (`bwb`) cutover | NOT RUN | Intentionally avoided modifying user's existing `bwb` cloud instance |

---

## 6. Remaining Limitations & Security Advisory

1. **In-memory test container:** Client close/reconnect recovery passed, but full server process restart with durable disk persistence (`rocksdb://` or `surrealkv://`) was **NOT RUN**.
2. **Managed cloud instance cutover:** Production deployment to SurrealDB Cloud (`bwb` or a dedicated new instance) and TLS (`wss://`) verification remain **NOT RUN**.
3. **Production-scale benchmark:** Current BM25 latency (`4.070 ms` p95) was measured on ~12 records in memory; benchmark at realistic multi-thousand-record scale on persistent storage before making capacity claims.
4. **Rollback trigger:** Keep `adapters/postgres/` and `migrations/` until production cutover and backup/restore drills pass on persistent SurrealDB.
5. **Security advisory (from earlier session):** Consider rotating the third-party `surrealdb` MCP bearer token if not already rotated after the earlier CLI redaction fix. No secret was ever committed or printed in this migration.
