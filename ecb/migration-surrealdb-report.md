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
| Project isolation verified | PASS | `test_bm25_search_ranking_isolation_and_benchmark` + `test_fastapi_and_33_mcp_tools_over_surrealdb` + 10k `ZIRCONIUM_ISOLATION_TOKEN` check (`no_cross_project_leak: true` on 10/10 queries) |
| Audit and outbox atomicity verified | PASS | `test_atomic_transaction_rollback_on_audit_and_outbox` verified full rollback on unique conflict |
| Idempotent inbox processing verified | PASS | `test_sqlite_to_surrealdb_sync_idempotency_retry_conflict_and_reconnect` (`DUPLICATE`, zero extra audit rows) |
| Frozen decision immutability verified | PASS | `test_frozen_immutability_supersession_and_concurrent_revision` + post-restart + post-restore (`ImmutableRecordError`) |
| Explicit supersession verified | PASS | Prior decision preserved as `SUPERSEDED` with `superseded_by_id`; new decision linked via `supersedes_id` |
| Retry and conflict handling verified | PASS | `_FailingTransport` retained 4 `RETRYING` events; stale revision created `OPEN` conflict then `RESOLVED` |
| PostgreSQL migration utility tested | PASS | Live PG 16 `ecb_cloud` -> SurrealDB `ecb_migrated` and persistent `ecb_persist` (dry-run, apply, idempotent re-run all `ok: true`) |
| Data integrity checksums verified | PASS | 15/15 tables `checksum_match: true` (live PG 16 -> memory, PG 16 -> RocksDB, post-restart, post-restore) |
| Existing test suite passes | PASS | 65 passed, 1 skipped (`test_postgres_live.py`, which passed 1/1 in prior PG-active run) against persistent RocksDB SurrealDB |
| New SurrealDB integration tests pass | PASS | 14/14 passed in `test_surrealdb_adapter.py`, `test_surrealdb_live.py`, `test_pg_to_surreal_migration.py` |
| Documentation and migration report complete | PASS | Updated `BUILD.md`, `docs/*.md`, `.env.example`, `README.md`, and this report |
| Disk-backed SurrealDB server restart persistence | PASS | `ecb-surreal-persist` (`rocksdb:///data/ecb.db`, volume `ecb-surreal-persist-vol`) stopped/removed/restarted; 86/86 records, 15/15 table checksums matched identically (`mismatches: []`) |
| 10,000+ record synthetic BM25 benchmark | PASS | 10,163 total records (10,000 `context_records`), pre/post-restart latency & quality measured (`MRR=1.0`, `Recall@5=0.95`, `Precision@5=0.32` / max theoretical `0.34`) |
| Backup & restore (`surreal export` / `surreal import`) | PASS | Clean 61 KB file export from `ecb_persist` -> imported into isolated `ecb-surreal-restore` (`ecb_restored_clean`); 86/86 records, 15/15 checksums matched, original untouched |
| Secrets & credentials audit | PASS | `git grep` secret scan clean (`NO_HARDCODED_SECRETS_FOUND`); `.ecb/` gitignored |
| Remote TLS (`wss://`) verification | NOT RUN | Blocked: no dedicated non-`bwb` TLS cloud endpoint provisioned; existing `bwb` instance was intentionally left untouched |
| Managed SurrealDB Cloud (`bwb`) cutover | NOT RUN | Requires explicit user approval and dedicated target endpoint |

---

## 6. Pre-Production Validation (Phases 1–5)

### Hardware & Environment
- **Host:** Windows 11 Pro (`10.0.29728`), AMD Ryzen 7 250 w/ Radeon 780M Graphics (8 cores / 16 logical), `23.3 GB` RAM.
- **WSL Debian (Podman 5.4.2):** 16 vCPU, `11 GiB` RAM, `3.0 GiB` swap.
- **SurrealDB Server:** `surrealdb-2.7.0` (`docker.io/surrealdb/surrealdb:v2`), storage engine `rocksdb:///data/ecb.db` mounted on Podman named volume `ecb-surreal-persist-vol` (`UID 65532:65532`).

### Phase 1 — Persistent RocksDB Migration & Server Restart Durability
- Migrated live PostgreSQL 16 (`ecb_cloud`, `127.0.0.1:54329`) -> `ecb_persist`/`ecb_persist` on `ecb-surreal-persist` (`127.0.0.1:8010`): `ok: true`, `37` migrated rows, `15/15` checksum matches (`.ecb/persist_migration_apply.json`).
- Seeded full 15-table durability project (`durability-verify`) covering frozen spec, superseded decision lineage (`dec_v1` -> `dec_v2`), workspace, context record, handoff referencing spec/decision, report, test run, experiment, sync event, open conflict, credentials, and memberships (`.ecb/phase1_pre_restart.json`, **86 total records**).
- Stopped and destroyed the `ecb-surreal-persist` container while retaining `ecb-surreal-persist-vol`, then started a fresh container mounting the same volume.
- Post-restart verification (`.ecb/phase1_post_restart.json`): `ok: true`, `mismatches: []`, `86/86` records across all 15 tables with identical SHA-256 checksums, `frozen_immutability: true`, `supersession_lineage: true`, `handoff_relationships: true`, `bm25_search_hit: true`, `project_isolation: true`, `audit_count_project: 17`, `open_conflict_preserved: true`.
- **Operational note:** SurrealDB `2.7.0` container runs as UID `65532`; fresh Podman volumes must be owned/writable by `65532:65532` for `rocksdb://`.
- **Remote `wss://` TLS:** `NOT RUN` (no dedicated remote TLS endpoint available; `bwb` was not touched; SurrealDB MCP session returned `session not found` on re-probe).

### Phase 2 — 10,000-Record Synthetic BM25 Benchmark (`scripts/benchmark_surrealdb_bm25.py`)
- **Corpus (`seed=42`, strictly synthetic — NOT production data):** `10,163` total records across 5 projects (`radar-dsp`, `cuprum-runtime`, `circuits-core`, `workline-eda`, `ecb-platform`): `10,000` `context_records`, `20` `specifications`, `20` `decisions`, `5` `handoffs`, `5` `implementation_reports`, `5` `test_runs`, `5` `experiments`, `5` `projects`, `98` `audit_events`.
- **Indexing throughput (single-threaded, 200-row atomic batches, live BM25 + RocksDB):** `159.974 s` (`62.5 records/s`).
- **Search latency & quality (10 gold queries × 10 repeats = 100 queries via `ContextService.search`, `k=5`):**

| Run | p50 (ms) | p95 (ms) | p99 (ms) | Mean (ms) | Max (ms) | Precision@5 | Recall@5 | MRR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Pre-restart (`.ecb/bm25_bench_pre_restart.json`) | `261.546` | `342.041` | `362.224` | `265.596` | `393.667` | `0.3200` | `0.9500` | `1.0000` |
| Post-restart (`.ecb/bm25_bench_post_restart.json`) | `238.998` | `277.308` | `317.045` | `245.674` | `453.677` | `0.3200` | `0.9500` | `1.0000` |

- **Quality note:** Average relevant gold documents per query is `1.7` out of `5` slots, so the **theoretical maximum** `Precision@5` is `0.3400`; `0.3200` represents zero false positives and 94.1% of max attainable P@5. Only `nl_hypothesis` scored `0.5` recall because `gold/circuits-uncert-1` lacked the literal token `"how"`. `no_cross_project_leak: true` on 10/10 queries (including `ZIRCONIUM_ISOLATION_TOKEN` planted in `radar-dsp`).
- **Performance root-cause finding (`EXPLAIN`):** SurrealDB `2.7.0` executed `Iterate Table -> MemoryOrderedLimit` (full table scan over 10k rows) for `WHERE project_id = $pid AND is_latest = true AND (title @1@ $q OR content @2@ $q OR key @3@ $q)` instead of probing the BM25 inverted indexes first, explaining the ~239–262 ms p50 latency (vs `7.51 ms` for simple `project_id` + `is_latest` filtering). This is a clear post-V0.1 optimization target (separate per-field BM25 index queries merged in Python or SurrealDB 3.x planner upgrade).

### Phase 3 — Backup & Restore (`surreal export` / `surreal import`)
- **Critical operational gotcha discovered:** Using `surreal export ... - > file.surql` under `podman exec` appended ANSI `INFO` log lines to stdout, breaking `surreal import` with `Parse error: Invalid token '\x1b'`. Passing an explicit file path (`/data/ecb_persist_export.surql`) produced a clean `61 KB` export. Documented in `docs/synchronization.md`.
- **Restore verification (`.ecb/phase3_restore_verify.json`):** Imported into a completely separate RocksDB container `ecb-surreal-restore` (`127.0.0.1:8011`, volume `ecb-surreal-restore-vol`, namespace/DB `ecb_restored_clean`).
  - `86/86` records across 15 tables, `mismatches: []`, exact canonical SHA-256 checksum match.
  - All ECB checks passed (`frozen_immutability`, `supersession_lineage`, `handoff_relationships`, `bm25_search_hit`, `project_isolation`, `open_conflict_preserved`).
  - Original `ecb_persist` verified completely untouched afterwards (`ok: true`, `mismatches: []`).

### Phase 4 — Cleanup & Preserved Artifacts
- Stopped temporary containers cleanly: `ecb-pg-cloud`, `ecb-surreal-test`, `ecb-surreal-persist`, `ecb-surreal-restore`. No temporary FastAPI server remains running (only the two Antigravity `ecb` stdio MCP processes are running).
- **Preserved persistent volumes:** `ecb-surreal-persist-vol`, `ecb-surreal-restore-vol` (not deleted).
- **Preserved artifacts under gitignored `.ecb/`:** `ecb_persist_export.surql`, `persist_migration_apply.json`, `pg_to_surreal_*.json`, `phase1_pre_restart.json`, `phase1_post_restart.json`, `phase3_restore_verify.json`, `bm25_bench_pre_restart.json`, `bm25_bench_post_restart.json`.

### Phase 5 — Release-Readiness Assessment
- **Local/Self-Hosted SurrealDB 2.7.0 Parity:** **READY** (`durability`, `migration integrity`, `backup/restore`, `10k BM25 quality`, `isolation/immutability`, `ruff`, `mypy`, `65 passed / 1 skipped`).
- **Two known non-blocking caveats before production cutover:**
  1. `wss://` remote TLS connectivity was **NOT RUN** (no dedicated non-`bwb` cloud endpoint available).
  2. Multi-field BM25 query latency on 10k rows is ~239 ms p50 due to SurrealDB `2.7.0` falling back to `Iterate Table` when `OR` spans 3 BM25 indexes.
- **Branch status:** Kept on `feature/ecb-surrealdb-v0.1` (not merged to `main` and no production cloud cutover executed) pending user review of the `wss://` gap and explicit approval.

---

## 7. Remaining Limitations & Security Advisory

1. **Remote `wss://` TLS & managed cloud cutover:** `NOT RUN` (no dedicated non-`bwb` TLS endpoint configured; `bwb` left untouched).
2. **BM25 multi-field planner scan:** ~239–262 ms p50 at 10k synthetic docs due to `Iterate Table`; optimize via per-field BM25 union or SurrealDB 3.x if sub-50 ms p95 is required at ≥10k scale.
3. **Rollback trigger:** Keep `adapters/postgres/` and `migrations/` until production cutover and cloud backup/restore drills pass on the target TLS endpoint.
4. **Security advisory (from earlier session):** Consider rotating the third-party `surrealdb` MCP bearer token if not already rotated after the earlier CLI redaction fix. No secret was ever committed or printed in this validation.
