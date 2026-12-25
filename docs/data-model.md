# ECB Data Model (V0.1)

All project-owned records are scoped to a `project_id`, use UUID4 string identifiers (`String(36)`), store timezone-aware UTC timestamps, and carry an explicit `schema_version` (`"1.0"`).

## Core Tables

| Table | Purpose | Key Constraints |
|---|---|---|
| `projects` | Top-level isolated engineering projects | `UNIQUE(slug)`, optimistic `revision` |
| `workspaces` | Local/remote workspace-to-project bindings | `UNIQUE(local_path, host_label)`, FK `project_id` |
| `specifications` | Versioned specs with lifecycle states and lineage | `UNIQUE(project_id, lineage_id, revision)`, immutable when `FROZEN`/`SUPERSEDED`/`REJECTED`/`ARCHIVED` |
| `decisions` | Architectural decisions with immutable frozen history | `UNIQUE(project_id, lineage_id, revision)`, explicit `supersedes_id` / `superseded_by_id` |
| `context_records` | Append-revision engineering context notes | `UNIQUE(project_id, lineage_id, revision)`, `is_latest` marker |
| `handoffs` | Implementation handoff tasks between clients | FK `project_id`, optimistic `revision`, status state machine |
| `implementation_reports` | Append-only implementation reports with commit provenance | FK `project_id`, optional FK `handoff_id` |
| `test_runs` | Append-only executed verification records | FK `project_id`, optional FK `report_id` |
| `experiments` | Append-only scientific/engineering experiment records | FK `project_id`, `evidence_kind` in `{simulated, measured, inferred, speculative}` |
| `sync_events` | Transactional outbox events written atomically with mutations | PK `event_id`, indexed `(status, next_retry_at)` |
| `sync_inbox` | Idempotency ledger for ingested remote events | PK `event_id` |
| `sync_conflicts` | Preserved revision/policy conflicts (never silently overwritten) | FK `project_id`, indexed `status` |
| `audit_events` | Append-only mutation audit trail | Indexed `project_id`, `actor_client_id`, `entity_type`, `entity_id`, `created_at` |
| `client_credentials` | Hashed per-client API keys with revocation flags | `UNIQUE(client_id)`, `UNIQUE(key_hash)` (SHA-256 only; plaintext never stored) |
| `project_memberships` | Server-side project access control mappings | `UNIQUE(project_id, client_id)` |

## Search Strategy

- **PostgreSQL (cloud node):** Native full-text search using `to_tsvector('english', ...)` and `plainto_tsquery('english', ...)`, ranked by `ts_rank(...)`.
- **SQLite (local node):** FTS5 virtual table `context_records_fts` ranked by `bm25(...)` with parameterized prefix-matched tokens and automatic fallback to case-insensitive `LIKE` if FTS5 is unavailable or the query contains punctuation only.

## Lifecycle State Machine

Valid states: `DRAFT`, `PROPOSED`, `APPROVED`, `FROZEN`, `SUPERSEDED`, `REJECTED`, `ARCHIVED`.

- Records in `FROZEN`, `SUPERSEDED`, `REJECTED`, or `ARCHIVED` cannot be updated in place.
- Transition to `SUPERSEDED` is only permitted through the explicit `supersede()` operation, which atomically creates revision `N+1` linked by `supersedes_id` and records the forward link `superseded_by_id` on the prior revision without modifying its content.

## Migrations

Schema management uses Alembic (`alembic.ini`, `migrations/env.py`, `migrations/versions/0001_initial_schema.py`) with `render_as_batch=True` so migrations work identically on SQLite and PostgreSQL.
