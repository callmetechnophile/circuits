# ECB Architecture (V0.1 — SurrealDB Cloud Revision)

ECB (Engineering Context Bridge) operates as a hybrid, multi-project engineering context layer connecting research/design clients (e.g., ChatGPT Web, Google Antigravity) with local implementation workspaces.

## Logical Layers

```mermaid
flowchart TB
    subgraph Clients["Client Layer"]
        AG["Google Antigravity (stdio MCP)"]
        RM["Remote MCP / HTTP Clients (Streamable HTTP / REST)"]
        GH["ChatGPT Web (GitHub Artifact Exchange)"]
    end

    subgraph Interface["Interface Layer (apps/)"]
        MCP["FastMCP Server (33 Tools, mcp==1.30.0)"]
        API["FastAPI Cloud API (/health, /ready, /api/v1/*)"]
    end

    subgraph Domain["Application & Policy Layer (ecb/)"]
        SVC["Services: Project, Workspace, Spec, Decision, Context, Audit, Auth, Sync, Coordination, Intelligence"]
        POL["Deterministic Policy Engine & State Machine"]
        SYNC["Outbox / Inbox Sync Engine"]
    end

    subgraph Persistence["Persistence Adapters (adapters/)"]
        SQLITE["SQLite Local Adapter (SQLAlchemy + Alembic + FTS5)"]
        SURREAL["SurrealDB Cloud Adapter (Native SDK 2.x + BM25 + BEGIN/COMMIT)"]
        PG["PostgreSQL Legacy / Rollback Adapter (SQLAlchemy + Alembic + tsvector)"]
    end

    AG --> MCP
    RM --> API
    RM --> MCP
    GH -. artifacts .-> SVC
    MCP --> SVC
    API --> SVC
    SVC --> POL
    SVC --> SYNC
    SVC --> SQLITE
    SVC --> SURREAL
    SVC -. rollback .-> PG
```

## Persistence Boundary & Dependency Injection

Application services depend strictly on repository protocols and the `UnitOfWork` contract in `ecb/repositories/interfaces.py`, wired via `build_container()` in `ecb/services/container.py`:

- **Local offline node (`ECB_NODE_MODE=local`):** Uses SQLite via `adapters/sqlite` and `adapters/persistence`.
- **Cloud node (`ECB_NODE_MODE=cloud`, `ECB_CLOUD_DATABASE_BACKEND=surrealdb`):** Uses the native SurrealDB adapter (`adapters/surrealdb/`), built on the official `surrealdb` Python SDK (`>=2.0,<3`). **Not** routed through SQLAlchemy/Alembic.
- **Cloud rollback node (`ECB_NODE_MODE=cloud`, `ECB_CLOUD_DATABASE_BACKEND=postgresql`):** Retains the existing SQLAlchemy + Alembic PostgreSQL adapter intact for migration rollback safety.

## SurrealDB Transactional Unit of Work

Verified live against SurrealDB `2.7.0` with `surrealdb==2.0.0`:

- SurrealDB 2.x does **not** implement interactive WebSocket session transactions (`session.begin_transaction()` is a 3.x API and returns `Method not found`).
- Multi-statement SurrealQL blocks (`BEGIN TRANSACTION; ...; COMMIT TRANSACTION;`) execute atomically over WebSocket: unique index violations and `THROW` statements roll back all prior staged writes in the transaction.
- `SurrealUnitOfWork` stages `CREATE`, `MERGE`, and conditional revision-checked updates (`IF (SELECT VALUE revision FROM ONLY $rid) != $exp { THROW 'CONFLICT: ...'; }; UPDATE ...`) and executes them in a single atomic transaction on `commit()`.

## Optional SurrealDB MCP Administration Boundary

Any configured SurrealDB MCP server is strictly an optional independent administration/inspection interface. ECB application services **never** invoke MCP tools as a database driver.

## Security & Provenance

- Per-client API keys stored as SHA-256 hashes, verified in constant time.
- Server-side project scoping on every read, search, write, and sync ingest.
- Immutable frozen decisions and explicit supersession chains.
- Zero shell execution in V0.1 (`git_commit_lookup` reads recorded provenance only).
