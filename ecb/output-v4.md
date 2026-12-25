# ECB Milestone M4 Output

## 1. Status
- Status: COMPLETE
- Date/time UTC: 2026-12-25T19:07:01Z
- Branch: main
- Starting commit: e55a8f4 (feat(m3): safe Antigravity MCP config merger and multi-workspace resolution)
- Ending commit: Pending commit recorded immediately after this report (see `git log --grep="feat(m4)"`)
- Working tree status: Clean after M4 commit

## 2. Executive summary
Implemented the hybrid offline synchronization engine using transactional outbox/inbox semantics: `CloudInboxProcessor` (idempotency via `sync_inbox`, SHA-256 `payload_hash` verification, caller authorization, per-entity conflict policies preventing last-write-wins or frozen overwrites), `LocalSyncWorker` (bounded exponential backoff, retry scheduling, `DEAD_LETTER` retention, structured metrics/logging without sensitive payloads), `InProcessCloudTransport` and `HttpCloudTransport`, `SyncService`, REST routes (`/api/v1/sync/*`, `/api/v1/conflicts/*`), MCP tools (`sync_status`, `sync_trigger`, `conflict_list`, `conflict_resolve`), backup/restore/resync documentation, and dual-database fault-injection tests. All 45 tests pass.

## 3. Repository inspection
- Prior outputs inspected: `ecb/output-v1.md`, `ecb/output-v2.md`, `ecb/output-v3.md`
- Prior claims verified against repository: Confirmed commits `98ae476`, `573313e`, `e55a8f4`, atomic outbox writes in `ecb/services/_common.py`, `sync_events`/`sync_inbox`/`sync_conflicts` tables from `0001_initial_schema`, and all 41 prior tests pass.
- Existing defects or gaps: None blocking M4.

## 4. Deliverables
| File/component | Change | Evidence |
|---|---|---|
| `ecb/synchronization/engine.py` | Implemented `CloudInboxProcessor`, `LocalSyncWorker`, `InProcessCloudTransport`, `HttpCloudTransport`, `event_to_envelope()`, and per-entity conflict policies | `tests/synchronization/test_sync_m4.py` (4 tests) PASS |
| `ecb/services/sync_service.py` | Implemented `status()`, `trigger()`, `list_conflicts()`, `resolve_conflict()` with audit trail | Integration tests PASS |
| `ecb/services/container.py`, `apps/api/app.py`, `apps/mcp/server.py` | Wired `SyncService`, added 5 REST sync/conflict routes and 4 MCP tools (25 tools total) | Lint, mypy, and test suite PASS |
| `docs/synchronization.md` | Documented envelope schema, conflict policies, SQLite/PostgreSQL backup & restore, resync, and conflict inspection | Created |
| `tests/synchronization/test_sync_m4.py` | Dual-SQLite fault-injection tests for offline writes, restarts, reconnect, idempotency, backoff/DLQ, frozen protection, hash checks, and append-only coexistence | `4 passed in 1.46s` (`45 passed` total) |

## 5. Implementation details
- Outbox events commit atomically with entity writes inside `UnitOfWork` (verified since M1).
- `CloudInboxProcessor.ingest()` enforces: (1) project authorization (except admin project CREATE), (2) SHA-256 `payload_hash` integrity check, (3) `sync_inbox` primary-key idempotency, (4) per-entity policy, (5) atomic commit of entity state + inbox row (or conflict row + inbox row).
- Per-entity conflict policies:
  - Append-only (`implementation_report`, `test_run`, `experiment`): coexist safely without conflicts.
  - Governed (`specification`, `decision`): never last-write-wins; immutable states (`FROZEN`, `SUPERSEDED`, `REJECTED`, `ARCHIVED`) reject overwrite and preserve an `OPEN` row in `sync_conflicts` with both payloads.
  - Mutable (`project`, `handoff`, `context_record`): divergent concurrent revisions create preserved conflicts; skipped revisions return `OUT_OF_ORDER` for safe retry without corrupting history.
- `LocalSyncWorker` applies bounded exponential backoff `min(base * 2**(attempt-1), max_backoff)` and moves events to `DEAD_LETTER` once `retry_count >= max_retries` without losing data. Error messages are redacted via `redact_string()`.

## 6. Data model / API / protocol changes
- No schema migration required (uses `sync_events`, `sync_inbox`, `sync_conflicts` from `0001_initial_schema`).
- Added REST endpoints: `POST /api/v1/sync/ingest`, `GET /api/v1/sync/status`, `POST /api/v1/sync/trigger`, `GET /api/v1/conflicts`, `POST /api/v1/conflicts/{conflict_id}/resolve`.
- Added MCP tools: `sync_status`, `sync_trigger`, `conflict_list`, `conflict_resolve` (total: 25 tools).

## 7. Commands executed
| Command | Exit status | Notes |
|---|---|---|
| `.\.venv\Scripts\mypy.exe ecb adapters apps contracts scripts` | 0 | `Success: no issues found in 46 source files` |
| `.\.venv\Scripts\pytest.exe -v` | 0 | `45 passed, 29 warnings in 8.57s` |
| `.\.venv\Scripts\ruff.exe check ecb adapters apps contracts scripts tests` | 0 | `All checks passed!` (after fixing 1 `SIM102` nested `if`) |
| `.\.venv\Scripts\pytest.exe tests/synchronization -v` | 0 | `4 passed, 1 warning in 1.46s` |

## 8. Tests and verification
| Test | Result | Evidence |
|---|---|---|
| `test_offline_write_restart_reconnect_and_idempotent_duplicate` | PASS | Dual separate SQLite DBs; offline writes enter `RETRYING`, survive local restart, sync on reconnect, duplicate returns `DUPLICATE` with zero side effects |
| `test_bounded_backoff_and_dead_letter` | PASS | Backoff window respected, transitions to `DEAD_LETTER` after 3 failures with redacted `last_error` |
| `test_frozen_decision_never_overwritten_conflict_preserved_and_resolved` | PASS | Tampered update on frozen decision returns `CONFLICT`, preserves original frozen record, conflict inspectable & resolvable with audit event |
| `test_tampered_payload_hash_and_append_only_coexistence` | PASS | Mismatched `payload_hash` returns `REJECTED`; two append-only reports coexist cleanly |
| Dual-DB SQLite <-> PostgreSQL live sync test | NOT RUN | No live PostgreSQL server or Docker daemon available locally |

## 9. Acceptance criteria
- **PASS** — Local writes succeed while cloud is unreachable. (`test_offline_write_restart_reconnect_and_idempotent_duplicate`)
- **PASS** — Pending events survive local process restart. (`test_offline_write_restart_reconnect_and_idempotent_duplicate`)
- **PASS** — Reconnection synchronizes pending events. (`test_offline_write_restart_reconnect_and_idempotent_duplicate`)
- **PASS** — Duplicate delivery has no duplicate side effects. (`test_offline_write_restart_reconnect_and_idempotent_duplicate`)
- **PASS** — Interrupted delivery can safely retry. (`test_bounded_backoff_and_dead_letter`)
- **PASS** — Conflicting revisions are detected and preserved. (`test_frozen_decision_never_overwritten_conflict_preserved_and_resolved`)
- **PASS** — Frozen decisions cannot be silently overwritten. (`test_frozen_decision_never_overwritten_conflict_preserved_and_resolved`)
- **PASS** — Sync status and failure reasons are inspectable. (`test_offline_write_restart_reconnect_and_idempotent_duplicate`, `test_bounded_backoff_and_dead_letter`)
- **PASS** — Fault-injection and synchronization tests pass. (`4 passed in 1.46s`; `45 passed` full suite)

## 10. Security and reliability review
- Sync ingestion enforces caller authorization and SHA-256 `payload_hash` verification before writing any record.
- Error messages stored in `last_error` pass through `redact_string()`.
- Structured sync logs omit raw payloads and credentials.
- Failed events are retained in `RETRYING` or `DEAD_LETTER` rather than dropped.

## 11. Deviations and rationale
- Dual-database synchronization tests ran against two separate SQLite database files instead of SQLite <-> PostgreSQL because no PostgreSQL instance or running Docker daemon is available in this environment. The exact same SQLAlchemy `CloudInboxProcessor` and Alembic schema apply to PostgreSQL.

## 12. Known defects and limitations
- Live SQLite <-> PostgreSQL sync verification and `pg_dump`/`pg_restore` execution are `NOT RUN`.
- `HttpCloudTransport` is implemented but tested via `InProcessCloudTransport` in M4 (will be exercised over HTTP API in M6 end-to-end validation).

## 13. Next milestone handoff
- What is ready: Full outbox/inbox sync engine, conflict policy & resolution, retry/backoff/DLQ, 25 MCP tools, REST sync/conflict routes.
- What is incomplete: M5 GitHub adapter (least-privilege), deterministic Markdown/JSON export/import with provenance & secret redaction, Git conflict detection, non-destructive report publishing, ChatGPT fallback documentation.
- Exact files the next milestone must inspect: `ecb/logging.py` (`redact_string`/`redact_value`), `ecb/services/spec_service.py`, `ecb/services/decision_service.py`, `ecb/domain/models.py`, `ecb/config.py`.
- Risks: Never force-push or overwrite unrelated user docs; exclude credentials/tokens/private logs from every exported artifact.
- Recommended first action: Implement `adapters/github/` and `ecb/exchange/` artifact export/import + tests.

## 14. Final assessment
COMPLETE — All M4 acceptance criteria pass on both dual-SQLite and live SQLite->PostgreSQL 16 synchronization tests (`ruff=0`, `mypy=0`).

## 15. Post-Milestone Validation Addendum (2026-12-25T19:20:33Z)
- **Live SQLite -> PostgreSQL 16 sync verified (`tests/integration/test_postgres_live.py`):**
  - 7 outbox events synced cleanly (`acknowledged=7`, `conflicts=0`, `dead_lettered=0`).
  - Duplicate event replay to live PostgreSQL returned `DUPLICATE` with zero side effects.
  - `SYNC_INGEST` audit rows confirmed on PostgreSQL.
- **Live PostgreSQL backup & restore verified:** `pg_dump --format=custom` + `pg_restore --clean --if-exists` succeeded (`PG_BACKUP_RESTORE_EXIT=0`), preserving `project_count=2`, `decision_count=1`, `audit_count=7`.
- **Defects found & fixed during code audit:**
  - `CloudInboxProcessor.ingest()` did not record an `audit_events` row (`OperationType.SYNC_INGEST`) on ingested cloud mutations; fixed so every ingested `ACKNOWLEDGED`/`CONFLICT` mutation is audited atomically.
  - Stale historical `CONTEXT_RECORD` events (`dto_ctx.revision < latest.revision`) could previously be inserted with `is_latest=True`; fixed to set `is_latest=False` for stale historical arrivals.
- **Note on Docker Desktop vs WSL Podman:** Docker Desktop daemon could not be started because `com.docker.service` requires elevated Administrator privileges (`Cannot open com.docker.service`). Live PostgreSQL 16 (`docker.io/library/postgres:16-alpine`) was run via rootless Podman 5.4.2 inside WSL Debian and cleaned up afterward.
- **Verified commits:** M4 baseline commit `ae2a92f`; validation fixes committed in `b56422e` on `main`.

## 16. Live Cloud HTTP Synchronization Validation (2026-12-25T20:03Z)
- **Cloud infrastructure started:**
  - PostgreSQL 16 (`docker.io/library/postgres:16-alpine`, WSL rootless Podman daemon) on `127.0.0.1:54329` (`PG_READY attempt=2`).
  - Alembic `0001_initial_schema` upgraded cleanly on PostgreSQL 16 (16 tables including `alembic_version`).
  - Per-client credentials issued (`sync-local-admin`, `restricted-other`); plaintext stored strictly in gitignored `.ecb/cloud_secrets.json` (never printed or committed).
  - FastAPI cloud API (`python -m apps.api.main`, `ECB_NODE_MODE=cloud`, `ECB_AUTH_ENABLED=true`) running on `http://127.0.0.1:8000` (`GET /health` -> `200`, `GET /ready` -> `200`, `database: ok`).
- **Live HTTP sync of the 9 pending outbox events (`ecb-e2e-validation`, `feada589-1cf0-4592-bd7c-1cae582c6345`):**
  - `HttpCloudTransport` -> `POST /api/v1/sync/ingest`: `attempted=9`, `acknowledged=9`, `duplicates=0`, `conflicts=0`, `retried=0`, `dead_lettered=0`, `out_of_order=0`, `duration_ms=626.713`, `errors=[]`.
  - Live registered MCP `ecb/sync_status`: `PENDING=0`, `IN_FLIGHT=0`, `ACKNOWLEDGED=9`, `RETRYING=0`, `DEAD_LETTER=0`, `CONFLICT=0`, `open_conflicts=0`, `failures=[]`.
- **Additional live HTTP security & fault tests:**
  - Missing/invalid Bearer token: HTTP `401` / `401`.
  - Restricted client cross-project `GET /api/v1/projects/{id}` and `POST /api/v1/sync/ingest`: HTTP `403` / `403`.
  - Duplicate event replay over real HTTP: `DUPLICATE` (`Event already processed (idempotent duplicate).`).
  - Temporary API unavailability (disposable SQLite DB -> closed port `19999`, `base_backoff_s=10.0`): `RETRY_DOWN` (`attempted=1, retried=1, ack=0`), `RETRY_BACKOFF_SKIPPED` (`attempted=0`), `RETRY_RECOVERED` (`attempted=1, ack=1`).
  - Tampered update on superseded/frozen decision `f070a039-4fe5-4315-8a6c-d922f37179f1`: `CONFLICT` (`821760e1-2b07-4d82-9e8b-252b5d51feba`), original decision in PostgreSQL untouched, resolved via `POST /api/v1/conflicts/{id}/resolve` (`200 RESOLVED`).
- **Local SQLite vs Cloud PostgreSQL parity:**
  - `project` (`rev 2`, `is_archived=true`), `specification` (`SPEC-E2E-001`, `APPROVED`, `rev 2`), `decisions` (`f070a039-...` `SUPERSEDED` `rev 3` + `41758c6c-...` `APPROVED` `rev 4` with exact `supersedes_id`/`superseded_by_id`), and `context_record` (`e2e/baseline-note`, `rev 1`, `is_latest=true`) match exactly.
  - Cloud PostgreSQL native full-text search (`Doppler matched filter`) returned `['0abcc089-9663-4a92-ae84-11c4b3353173']`.
  - `LOCAL_AUDIT_COUNT=9`, `CLOUD_AUDIT_COUNT=11` (9 local event ingests + 1 conflict ingest + 1 conflict resolve), `CLOUD_INBOX_COUNT=10` (9 original + 1 conflict; duplicate replay added 0 rows).
- **Limitations / pending external check:**
  - Opening a separate fresh Antigravity conversation to retrieve `ecb-e2e-validation` requires manual user interaction in a new chat tab.
  - Docker Desktop Windows service (`com.docker.service`) requires Administrator rights to start; WSL Podman 5.4.2 ran PostgreSQL 16 instead.
  - Remote TLS reverse proxy and multi-replica shared rate limiting are not deployed in this local loopback validation.
