# ECB Data Model (Local-First SurrealDB V0.1)

All project-owned records are scoped to a `project_id`, use UUID4 string identifiers, store timezone-aware UTC ISO-8601 timestamps, and carry `schema_version: "1.0"`.

## Collections (15 Canonical Tables)

Defined idempotently as `SCHEMALESS` in `adapters/surrealdb/schema.py` with explicit `UNIQUE` and lookup indexes:

| Collection | Purpose | Key Constraints |
|---|---|---|
| `projects` | Top-level isolated engineering projects | `UNIQUE(slug)`, optimistic `revision` |
| `workspaces` | Local workspace-to-project bindings | `UNIQUE(local_path, host_label)` |
| `specifications` | Versioned specs with lifecycle states and lineage | `UNIQUE(project_id, lineage_id, revision)`, immutable when frozen/superseded/rejected/archived |
| `decisions` | Architectural decisions with immutable frozen history | `UNIQUE(project_id, lineage_id, revision)`, explicit `supersedes_id` / `superseded_by_id` |
| `context_records` | Append-revision engineering context notes + BM25 FTS | `UNIQUE(project_id, lineage_id, revision)`, `is_latest`, BM25 `ecb_en` on `title`/`content`/`key` |
| `handoffs` | Implementation handoff tasks | Indexed `project_id`, `status`, optimistic `revision` |
| `implementation_reports` | Append-only reports with commit provenance | Indexed `project_id`, `commit_sha` |
| `test_runs` | Append-only verification records | Indexed `project_id`, `status` |
| `experiments` | Append-only experiment records | Indexed `project_id`, `evidence_kind` in `{simulated, measured, inferred, speculative}` |
| `audit_events` | Append-only mutation audit trail | Indexed `project_id`, `actor_client_id`, `entity_type`/`entity_id`, `created_at` |
| `client_credentials` | Hashed per-client API keys with revocation flags | `UNIQUE(client_id)`, `UNIQUE(key_hash)` |
| `project_memberships` | Server-side project access control mappings | `UNIQUE(project_id, client_id)` |
| `sync_events` *(historical provenance)* | Retained legacy outbox records from pre-local-first era | `UNIQUE(event_id)` (no new rows emitted by default) |
| `sync_inbox` *(historical provenance)* | Retained legacy inbox ledger | `UNIQUE(event_id)` |
| `sync_conflicts` *(historical provenance)* | Preserved conflicts resolvable with audit trail | Indexed `project_id`, `status` |

## Full-Text Search

Native SurrealDB BM25 search using English analyzer `ecb_en` (`TOKENIZERS blank, class, punct FILTERS lowercase, snowball(english)`) across `title`, `content`, and `key`, sorted deterministically (`_score DESC, created_at DESC, entity_id ASC`) with bounded cross-field OR fallback and parameterized substring fallback.

## Record ID & Null Semantics

- Domain UUIDs are stored both as SurrealDB `RecordID(table, key)` and as `entity_id` (`audit_id` on `audit_events`, `conflict_id` on `sync_conflicts`, `event_id` on `sync_events`/`sync_inbox`).
- SurrealDB omits `NONE` fields on readback; repository mappers handle optional fields via `.get(...)`, and migration checksums normalize `None` recursively.
