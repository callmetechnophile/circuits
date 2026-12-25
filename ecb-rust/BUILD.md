# ECB Rust V0.1 — Master Build Specification

## 1. Purpose and authority

Build an independent Rust implementation of the Engineering Context Bridge described by `../ecb/BUILD.md`. Preserve its product behavior, domain model, logical MCP tool names, security boundaries, hybrid local/cloud topology, synchronization semantics, audit requirements and acceptance targets. This document changes the implementation language and technology choices only.

The existing Python plan and implementation on `main` are the functional reference. Do not edit or replace them. Do not port Python code mechanically; design idiomatic Rust modules and explicit traits.

## 2. Frozen Rust implementation choices

| Concern | Rust implementation |
|---|---|
| Language | Stable Rust, edition 2024 |
| HTTP API | Axum |
| Async runtime | Tokio |
| Serialization | Serde + serde_json |
| Validation | Explicit domain constructors; validator only where useful |
| Persistence | SQLx |
| Local database | SQLite |
| Cloud database | PostgreSQL |
| Identifiers | UUID |
| Time | time or chrono; UTC |
| Errors | thiserror in domain; anyhow only at application boundary |
| Tracing | tracing + tracing-subscriber |
| Configuration | Environment-backed typed config |
| API schema | OpenAPI via utoipa or equivalent after route design |
| MCP | Rust MCP SDK selected only after a compatibility spike |
| Migrations | SQLx migrations |
| Tests | cargo test; integration tests with disposable databases |
| Packaging | Cargo workspace; container-compatible |

Do not introduce Python as a runtime dependency. Python may be used only as an external test/reference tool if necessary, and must not be required to run ECB Rust.

## 3. Architecture

Use a modular workspace with clear dependency direction:

- `crates/ecb-domain`: entities, identifiers, value objects, state transitions, domain errors; no network or database dependencies.
- `crates/ecb-application`: use cases, service traits, authorization/policy interfaces; depends on domain.
- `crates/ecb-storage`: SQLx repositories, migrations, transaction/outbox implementation; depends on domain/application.
- `crates/ecb-api`: Axum routes, DTOs, authentication middleware, health/readiness; delegates to application services.
- `crates/ecb-mcp`: MCP transport and tool adapters; thin handlers only. Add after SDK/transport verification.
- `crates/ecb-sync`: outbox/inbox worker, retries, idempotency and conflict handling.
- `apps/ecb-server`: binary composition root and configuration.
- `contracts/`: versioned JSON fixtures shared with the Python implementation.
- `tests/`: cross-crate, contract, integration, sync and security tests.

Keep domain logic independent of Axum, SQLx and MCP. Use traits at persistence and external-service boundaries. Avoid trait abstraction where it adds no testability or portability.

## 4. Required domain entities

Implement at minimum: projects, workspaces, specifications, decisions, context records, handoffs, implementation reports, test runs, experiments, sync events, audit events, client credential metadata and project memberships.

All project-owned records require project scope. Use UUIDs, UTC timestamps and explicit schema versions for exchanged payloads.

Support entity-appropriate states from DRAFT, PROPOSED, APPROVED, FROZEN, SUPERSEDED, REJECTED and ARCHIVED. Validate transitions in domain/application logic. Frozen records cannot be updated in place. Supersession creates a new revision and an explicit relationship.

## 5. Persistence and transaction invariants

- Use SQLx migrations; never rely on runtime schema auto-creation.
- Support SQLite locally and PostgreSQL in cloud.
- Use transactions for entity + audit + outbox writes.
- Enforce idempotency with database uniqueness constraints.
- Use optimistic revision checks for concurrent writes.
- Acknowledge a mutation only after durable commit.
- Preserve failed sync events for diagnosis and retry.
- Do not silently overwrite conflicting revisions.

## 6. API and MCP contracts

Preserve the logical tool contract in `../ecb/BUILD.md`: project, context, specification/decision, handoff/report, engineering evidence, sync/conflict and audit operations. Implement only operations backed by tested use cases.

REST API is a transport adapter, not the source of business rules. MCP handlers must delegate to the same application services. Required transports: local stdio and remote Streamable HTTP, subject to verified SDK support. If the selected Rust SDK does not support a required transport or capability, document the gap and implement a standards-compliant adapter only if feasible; otherwise mark the capability blocked rather than faking it.

Do not assume custom remote MCP connectivity is available in every ChatGPT plan/workspace. Keep GitHub-backed versioned artifacts as the fallback.

## 7. Security

- Per-client credentials and server-side project authorization.
- TLS for remote traffic.
- No secrets in source, fixtures, logs or exports.
- Redact tokens and sensitive content from tracing.
- Request size limits, rate limits and safe error responses.
- Credential revocation before remote multi-client deployment.
- No arbitrary shell execution.
- Database is never exposed directly to clients.
- Treat repository and retrieved content as untrusted input.

## 8. Synchronization

Use transactional database-backed outbox/inbox. Local writes must persist offline. Delivery must be retryable and idempotent. Detect concurrent revisions and preserve both sides as a conflict requiring explicit resolution. Do not claim zero data loss without fault-injection evidence.

## 9. Acceptance targets

Carry over the Python baseline targets; these are targets to measure, not achieved claims:

- Local context retrieval p95 < 300 ms.
- Cloud context retrieval p95 < 1 s.
- Zero loss of acknowledged local writes.
- Idempotent duplicate event processing.
- No cross-project data leakage.
- 100% mutation audit coverage.
- Zero silent frozen-decision overwrites.
- 100% pass rate for shared contract tests.

## 10. Milestones

1. Domain, persistence, migrations and shared contracts.
2. Axum API and verified MCP server.
3. Antigravity integration and safe global configuration.
4. Hybrid offline synchronization.
5. GitHub and ChatGPT-compatible context exchange.
6. Autonomous coordination, deterministic policy and hardening.

Each milestone is sequential. Read this file, the milestone prompt and all prior Rust output reports; inspect actual code and tests; implement; run checks; record exact evidence. Stop after each milestone. Do not mark COMPLETE if any mandatory criterion is FAIL or NOT RUN.

## 11. Definition of done

ECB Rust V0.1 is done only when all six milestones are evidence-backed, API/MCP contracts work, SQLite and PostgreSQL paths are validated, offline sync and recovery pass, project isolation and frozen revision protections pass, audit coverage is demonstrated, GitHub handoff is idempotent, security controls are tested, and setup/backup/recovery are documented.

## 12. Current status

Bootstrap only. The Axum health endpoint is the first implementation slice. All product capabilities beyond that are pending until implemented and tested.
