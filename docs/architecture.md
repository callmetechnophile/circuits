# ECB Architecture (Local-First SurrealDB + Encrypted Google Drive Backup)

> **Status on `feature/ecb-local-surrealdb`:** Cloud database synchronization, PostgreSQL, SQLAlchemy, and Alembic are **retired**. A single local, persistent, disk-backed **SurrealDB** instance is the sole authoritative application database. Google Drive (via the installed Antigravity `gdrive` plugin CLI) serves strictly as an external encrypted backup destination for disaster recovery.

```mermaid
flowchart TB
    subgraph Clients["Local Clients"]
        AG["Google Antigravity (stdio MCP, 36 tools)"]
        API_C["Local HTTP / Streamable HTTP Clients (127.0.0.1)"]
        CLI["scripts/ecb_backup.py (Manual / OS Scheduler)"]
    end

    subgraph App["ECB Application (Python / FastAPI / Official MCP SDK)"]
        MCP["FastMCP Server (apps/mcp/)"]
        API["FastAPI Local API (apps/api/)"]
        SVC["Services + Deterministic Policy Engine (ecb/)"]
        BKP["Encrypted Backup Service (ecb/backup/ — AES-256-GCM)"]
    end

    subgraph Store["Sole Authoritative Local Store"]
        SURREAL["Local Persistent SurrealDB 2.7.0\n(rocksdb://, 127.0.0.1:8010, auth required)"]
    end

    subgraph DR["External Backup Destination (Optional / Offline-Safe)"]
        KEY["External Key File (~/.ecb/backup.key)\nNever uploaded, never committed"]
        GDRIVE["Google Drive (ECB-Backups folder)\nEncrypted .surql.enc + .manifest.json"]
    end

    AG --> MCP
    API_C --> API
    API_C --> MCP
    CLI --> BKP
    MCP --> SVC
    API --> SVC
    SVC --> SURREAL
    MCP --> BKP
    API --> BKP
    BKP --> SURREAL
    KEY -. decrypt/encrypt .-> BKP
    BKP -. encrypted archives only .-> GDRIVE
```

## Key Architectural Invariants

1. **Offline-first operation:** Every ordinary read, search, create, update, transition, supersede, and audit query executes against local SurrealDB on `127.0.0.1`. No internet connection is required.
2. **Single database authority:** Local SurrealDB (`rocksdb://`) is the only runtime database. PostgreSQL, SQLite runtime adapters, SQLAlchemy, Alembic, and distributed inbox/outbox synchronization are removed on this branch (historical code remains preserved on `main` and `feature/ecb-surrealdb-v0.1`).
3. **Historical provenance preserved:** The `sync_events`, `sync_inbox`, and `sync_conflicts` collections remain in SurrealDB to preserve migrated provenance records (e.g., the 9 legacy events from `.ecb/ecb_local.db`), and `conflict_list` / `conflict_resolve` / `sync_status` remain inspectable, while new local mutations set `emit_outbox=False` by default.
4. **Encrypted external backup only:** Plaintext `.surql` exports are created strictly inside ephemeral temp directories, hashed with SHA-256, encrypted with **AES-256-GCM** using a locally held key outside the repository, and deleted before upload.
5. **Safe restore:** Restore verification always imports into a **new isolated temporary namespace/database** and never overwrites the active database automatically.
