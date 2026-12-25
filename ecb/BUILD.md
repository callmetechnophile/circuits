# ECB — Engineering Context Bridge
## Master Build Specification and Milestone Orchestrator

**Project:** Engineering Context Bridge (ECB)  
**Baseline:** V0.1  
**Document role:** Master execution contract for Google Antigravity  
**Architecture:** Global, hybrid, multi-project, autonomous-with-policy-enforcement  
**Primary clients:** ChatGPT Web and Google Antigravity  
**Primary interface:** Model Context Protocol (MCP)

---

# 1. Mission

Build ECB as a reusable engineering context infrastructure that connects research/design conversations with implementation work across multiple Antigravity workspaces.

ECB must provide a persistent, versioned, auditable shared context layer. It must reduce repeated prompt transfer without requiring raw conversation-history synchronization.

The system has two operating environments:

- **Local node:** Runs on the developer's computer, supports Antigravity, local repositories, local persistence and offline operation.
- **Cloud node:** Provides shared persistence, remote APIs, synchronization and an optional remote MCP endpoint.

The authoritative engineering state is stored in structured records. Git remains authoritative for source code.

## 1.1 Primary outcomes

1. Register and isolate multiple engineering projects.
2. Store specifications, decisions, handoffs, implementation reports, experiments and test results.
3. Expose context and workflow operations through MCP.
4. Make the local node usable while offline.
5. Synchronize local changes with the cloud reliably.
6. Preserve provenance, revision history and auditability.
7. Allow autonomous updates within explicit policy boundaries.
8. Make implementation outputs retrievable by ChatGPT through a supported integration path.
9. Avoid dependence on native ChatGPT MCP access; the system must remain useful with GitHub-backed artifacts.

# 2. Frozen architecture decisions

These are baseline constraints. Do not silently replace them.

| Area | Baseline decision |
|---|---|
| Project coverage | Global multi-project |
| Hosting | Hybrid: local execution + cloud-synchronized knowledge |
| Authority | Autonomous updates subject to deterministic policy enforcement |
| Backend language | Python |
| MCP | Official MCP Python SDK |
| HTTP API | FastAPI |
| Validation | Pydantic |
| ORM/migrations | SQLAlchemy + Alembic |
| Cloud database | PostgreSQL |
| Local database | SQLite |
| Source control | Git/GitHub |
| Local MCP transport | stdio |
| Remote MCP transport | Streamable HTTP |
| Initial search | PostgreSQL full-text search |
| Semantic search | Deferred |
| Event transport | Transactional outbox/inbox using database persistence |
| Cloud deployment | Container-compatible; provider-neutral initially |

### 2.0.1 Architecture Revision — SurrealDB Cloud Persistence (`feature/ecb-surrealdb-v0.1`)

On branch `feature/ecb-surrealdb-v0.1`, the cloud database backend is revised to support **SurrealDB** as the native cloud persistence layer via the official `surrealdb` Python SDK (`>=2.0,<3`), configured with `ECB_CLOUD_DATABASE_BACKEND=surrealdb`.

- **Unchanged frozen decisions:** Python, FastAPI, official Python MCP SDK (33 tool contracts), Pydantic, SQLite for local offline nodes, Git/GitHub authority, stdio/Streamable HTTP transports, deterministic policy engine, frozen decision immutability, zero shell execution, and transactional outbox/inbox semantics.
- **SurrealDB persistence boundary:** Native adapter under `adapters/surrealdb/` (not forced through SQLAlchemy/Alembic) implementing all 15 entities, explicit `UNIQUE`/lookup indexes, BM25 English full-text search, and atomic multi-statement `BEGIN TRANSACTION; ...; COMMIT TRANSACTION;` Unit of Work.
- **SurrealDB MCP boundary:** Any external SurrealDB MCP server is strictly optional for administration/verification and is **never** used as ECB's application database driver.
- **Rollback preservation:** The existing PostgreSQL adapter (`adapters/postgres/`, `migrations/`) remains intact (`ECB_CLOUD_DATABASE_BACKEND=postgresql`) until production cutover and rollback validation are signed off. See [`ecb/migration-surrealdb-report.md`](migration-surrealdb-report.md).

### 2.0.2 Architecture Revision — Local-First SurrealDB + Google Drive Backup (`feature/ecb-local-surrealdb`)

On branch `feature/ecb-local-surrealdb`, the **cloud database architecture is retired**:

- **Sole authoritative database:** One local persistent SurrealDB (`rocksdb://`) bound strictly to loopback (`127.0.0.1`) with local authentication.
- **Removed:** PostgreSQL adapter, SQLite runtime adapter, SQLAlchemy, Alembic, cloud database config, cloud HTTP sync endpoints (`/api/v1/sync/ingest`, `/api/v1/sync/trigger`), `sync_trigger` MCP tool, and distributed outbox emission (`emit_outbox=False` default).
- **Retained:** Python, FastAPI, official MCP Python SDK (36 tools including `backup_create`, `backup_list`, `backup_verify_restore`, `backup_retention`), Pydantic, deterministic policy engine, frozen decision immutability, zero shell execution, and historical `sync_events`/`sync_inbox`/`sync_conflicts` collections for migrated provenance.
- **External backup:** Authenticated **AES-256-GCM** encrypted SurrealQL exports with SHA-256 manifests and retention policies, targeting Google Drive via Antigravity's installed `gdrive` plugin CLI (`ECB-Backups` folder). See [`ecb/migration-local-surrealdb-report.md`](migration-local-surrealdb-report.md).

## 2.1 Authority and integrity rules

Autonomous does not mean unrestricted.

- Agents may create implementation reports, test reports, experiments, task updates and specification proposals autonomously.
- Approved or frozen decisions must never be silently overwritten.
- A change to a frozen decision creates a new revision and explicit supersession relationship.
- Historical records are retained.
- Destructive operations are disabled by default.
- Shell execution is not an ECB capability in V0.1.
- Every mutation must record actor, origin, timestamp, entity, revision and provenance.
- The LLM may propose updates; deterministic application code validates and commits them.
- Git remains authoritative for source code and commit history.

# 3. System architecture

## 3.1 Logical layers

1. **Client layer**
   - ChatGPT Web
   - Google Antigravity
   - Future MCP-compatible clients

2. **MCP interface**
   - Tool discovery and invocation
   - Resources and prompts where useful
   - stdio for local clients
   - Streamable HTTP for remote clients

3. **Application services**
   - Project service
   - Context service
   - Specification service
   - Decision service
   - Handoff service
   - Implementation-report service
   - Test/experiment service
   - Synchronization service
   - Audit service
   - Policy service

4. **Policy and intelligence**
   - Project scoping
   - Context retrieval and ranking
   - Conflict detection
   - Revision validation
   - Autonomous update policy

5. **Persistence**
   - PostgreSQL cloud authority
   - SQLite local store/cache
   - Git repositories
   - Optional object storage for large artifacts

6. **Infrastructure**
   - Local daemon
   - Cloud API
   - Sync worker
   - Authentication
   - Logging, backups and monitoring

## 3.2 Required data entities

At minimum, model:

- `projects`
- `workspaces`
- `specifications`
- `decisions`
- `context_records`
- `handoffs`
- `implementation_reports`
- `test_runs`
- `experiments`
- `sync_events`
- `audit_events`
- `client_credentials` or equivalent credential metadata
- `project_memberships` or equivalent authorization records

All project-owned records must be scoped to a `project_id`.

Use UUID identifiers. Store timestamps in UTC. Use explicit schema versions for externally synchronized payloads.

## 3.3 Specification and decision states

Support at least:

- `DRAFT`
- `PROPOSED`
- `APPROVED`
- `FROZEN`
- `SUPERSEDED`
- `REJECTED`
- `ARCHIVED`

Do not assume every record uses every state. Enforce valid transitions by entity type.

A frozen record is immutable in place. Changes create a new revision. A new revision may supersede the previous revision only through an explicit operation that records the relationship and actor.

# 4. Repository structure

Create or adapt the repository to a clean, maintainable structure. Do not overwrite existing project files without inspecting them first.

```text
engineering-context-bridge/
├── BUILD.md
├── build-v1.md
├── output-v1.md
├── build-v2.md
├── output-v2.md
├── build-v3.md
├── output-v3.md
├── build-v4.md
├── output-v4.md
├── build-v5.md
├── output-v5.md
├── build-v6.md
├── output-v6.md
├── pyproject.toml
├── README.md
├── .env.example
├── apps/
│   ├── api/
│   ├── mcp/
│   ├── local_daemon/
│   └── sync_worker/
├── ecb/
│   ├── domain/
│   ├── services/
│   ├── repositories/
│   ├── policies/
│   ├── synchronization/
│   ├── events/
│   └── security/
├── adapters/
│   ├── postgres/
│   ├── sqlite/
│   ├── github/
│   └── filesystem/
├── contracts/
├── migrations/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── synchronization/
│   └── security/
├── deployment/
│   ├── docker/
│   └── cloud/
└── docs/
    ├── architecture.md
    ├── data-model.md
    ├── security.md
    ├── synchronization.md
    └── operations.md
```

This is a target structure, not permission to create empty directories without functionality. Adapt names if the repository already has a sound convention, and document any deviation.

# 5. Milestone sequence

Milestones must be executed in order. Each milestone has:
- A build prompt: `build-vX.md`
- A persistent completion report: `output-vX.md`

| Milestone | Build prompt | Output report | Scope |
|---|---|---|---|
| M1 | `build-v1.md` | `output-v1.md` | Core domain, persistence, migrations, contracts |
| M2 | `build-v2.md` | `output-v2.md` | MCP server and application API |
| M3 | `build-v3.md` | `output-v3.md` | Global Antigravity integration |
| M4 | `build-v4.md` | `output-v4.md` | Hybrid offline synchronization |
| M5 | `build-v5.md` | `output-v5.md` | GitHub and ChatGPT-compatible handoff path |
| M6 | `build-v6.md` | `output-v6.md` | Autonomous coordination, policy and hardening |

## 5.1 Mandatory milestone execution protocol

At the beginning of every milestone:

1. Read this `BUILD.md` completely.
2. Read the current milestone's `build-vX.md` completely.
3. Read all available earlier `output-v*.md` files in milestone order.
4. Inspect the actual repository, Git status, branches, recent commits and existing tests.
5. Compare reported prior outputs against the actual code and test state.
6. Treat repository evidence as authoritative over an inaccurate prior report.
7. Identify missing, incomplete or regressed prior deliverables.
8. Do not restart or rewrite completed work without a documented technical reason.
9. Implement only the current milestone and necessary prerequisite repairs.
10. Run the required tests and record exact commands and results.
11. Update the current `output-vX.md` with evidence, limitations and handoff notes.
12. Update project documentation and status.
13. Leave the repository in a coherent, reproducible state.

At the end of a milestone, do not automatically begin the next milestone. Stop after writing the output report and provide a concise completion summary.

## 5.2 Output report requirements

Each `output-vX.md` must be a factual engineering report, not a narrative of intentions.

It must contain:

- Milestone and completion status.
- Date/time in UTC.
- Repository and branch.
- Starting commit and ending commit, if available.
- Deliverables created or modified.
- Architecture and implementation decisions.
- Database migrations and schema changes.
- Commands executed.
- Test names, counts and actual pass/fail results.
- Manual verification performed.
- Known defects and limitations.
- Security implications.
- Deviations from `BUILD.md` and why.
- Acceptance-criteria checklist with evidence.
- Exact next-milestone handoff instructions.

Never fabricate a test result, commit hash, deployment, credential, endpoint or successful integration. Mark anything not run as `NOT RUN`.

# 6. Cross-cutting engineering requirements

## 6.1 Code quality

- Use type hints.
- Validate external input at boundaries.
- Separate domain logic from transport and persistence.
- Keep MCP handlers thin; delegate to application services.
- Use dependency injection where it improves testability.
- Use structured logging.
- Avoid global mutable state.
- Avoid hidden network calls from domain logic.
- Pin or constrain dependencies in `pyproject.toml`.
- Include reproducible setup instructions.

## 6.2 Database and transaction rules

- Use migrations for schema changes.
- Do not rely on `create_all()` as the production migration strategy.
- Use transactions for related writes.
- Use uniqueness constraints for idempotency keys.
- Use optimistic concurrency or explicit revision checks for mutable records.
- Store event and entity updates atomically when using an outbox.
- Never report success before durable commit.

## 6.3 Security

- Never commit secrets.
- Provide `.env.example` with placeholders only.
- Use per-client credentials.
- Enforce project-scoped authorization server-side.
- Use TLS for remote traffic.
- Redact secrets and sensitive values from logs.
- Treat repository content and retrieved documents as untrusted data.
- Do not execute arbitrary code or shell commands through ECB.
- Add credential rotation/revocation support before remote multi-client deployment.
- Do not expose the database directly to MCP clients.

## 6.4 Reliability

- Make retries safe.
- Make event processing idempotent.
- Preserve failed events for diagnosis.
- Do not drop local writes when offline.
- Detect revision conflicts instead of silently overwriting.
- Add health/readiness checks.
- Provide backup and restore documentation for cloud persistence.

## 6.5 Observability

Use structured logs with:
- `request_id`
- `event_id`
- `project_id`
- `client_id`
- `operation`
- `result`
- `duration_ms`

Do not log access tokens, secrets or full sensitive source content.

# 7. Initial MCP tool contract

The tool names below are the intended logical API. Implement only tools whose underlying service exists and is tested. Do not expose placeholder handlers that claim success.

## Project
- `project_list`
- `project_register`
- `project_get`
- `project_update`

## Context
- `context_get`
- `context_search`
- `context_publish`
- `context_history`

## Specifications and decisions
- `spec_get`
- `spec_publish`
- `decision_create`
- `decision_get`
- `decision_supersede`

## Implementation coordination
- `handoff_create`
- `handoff_get`
- `handoff_status`
- `implementation_report`

## Engineering evidence
- `git_diff`
- `git_commit_lookup`
- `test_report`
- `experiment_publish`
- `architecture_review`

## Synchronization and audit
- `sync_status`
- `sync_trigger`
- `conflict_list`
- `conflict_resolve`
- `audit_query`

All write operations must validate client identity, project access, payload schema, revision and policy before committing.

# 8. Acceptance targets

These are design targets, not claims of achieved performance. Measure them and report actual results.

| Metric | Target |
|---|---:|
| Local context retrieval p95 | < 300 ms |
| Cloud context retrieval p95 | < 1 s |
| Acknowledged local write loss | 0 |
| Duplicate event processing | Idempotent |
| Project isolation | No cross-project leakage |
| Mutation audit coverage | 100% |
| Frozen decision silent overwrite | 0 |
| Contract test pass rate | 100% |

Do not optimize prematurely. First prove correctness, isolation, persistence and recovery.

# 9. ChatGPT connectivity constraint

Do not assume that every ChatGPT plan or workspace can connect to an arbitrary custom remote MCP server.

Implement the ECB remote MCP endpoint independently of ChatGPT. Treat native ChatGPT custom MCP connectivity as an optional client integration whose availability must be verified against the user's actual workspace.

The fallback workflow is:
- Store approved specifications and decisions in the shared GitHub repository or project documentation.
- Store implementation reports and handoff summaries in versioned files.
- Make these records retrievable through the user's connected GitHub integration or repository access.
- Do not claim that this provides live bidirectional MCP connectivity.

# 10. Definition of done for ECB V0.1

ECB V0.1 is complete only when:

1. A project can be registered and retrieved.
2. Project-scoped context can be created, searched and versioned.
3. Decisions and specifications preserve immutable history.
4. MCP clients can invoke implemented and tested tools.
5. Antigravity can use the global MCP configuration.
6. Local writes persist through restart.
7. Offline events synchronize without duplicate effects.
8. Conflicts are detected and preserved.
9. GitHub-backed artifacts can carry context between environments.
10. Autonomous reports update project state under policy.
11. Unauthorized project access is rejected.
12. Automated tests cover core, integration, synchronization and security paths.
13. Setup, configuration, backup and recovery are documented.
14. All six milestone output reports are complete and evidence-based.

---

# 11. How to execute

Start with `build-v1.md`.

After M1 completes, inspect `output-v1.md`. Then execute `build-v2.md`, which must verify M1 before adding M2. Continue in order through M6.

**Do not execute all milestones as one giant coding task.** The output files are the persistent handoff boundary between milestones.

If a milestone fails its acceptance criteria:
- Record the failure in its output file.
- Do not mark it complete.
- Repair the current milestone before moving forward.
- Preserve the evidence and explain any unavoidable deviation.

The final goal is a tested, maintainable engineering context system—not merely a generated codebase.