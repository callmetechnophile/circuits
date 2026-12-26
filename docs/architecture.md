# CIRCUIT Architecture (Local-First SurrealDB + Multi-Agent MCP Connectivity)

> **Canonical identity:** **CIRCUIT** — *A tool that connects web agents to local IDEs.* *(Formerly ECB / Engineering Context Bridge; legacy identifiers preserved per [`docs/rebranding-audit.md`](rebranding-audit.md).)*

> **Status:** Cloud database synchronization, PostgreSQL, SQLAlchemy, and Alembic are **retired**. A single local, persistent, disk-backed **SurrealDB** instance is the sole authoritative application database. Google Drive (via the installed Antigravity `gdrive` plugin CLI) serves strictly as an external encrypted backup destination for disaster recovery.

```mermaid
flowchart TB
    subgraph Clients["Clients"]
        AG["Google Antigravity (Local STDIO MCP)"]
        CG["ChatGPT Web"]
        TUN["OpenAI tunnel-client (Outbound HTTPS:443 only)"]
        CLI["scripts/ecb_backup.py (Manual / OS Scheduler)"]
    end

    subgraph App["CIRCUIT Application (Python / FastAPI / mcp==1.30.0)"]
        MCP_S["FastMCP STDIO (37 tools)"]
        MCP_H["FastMCP Streamable HTTP /mcp (127.0.0.1:8000)"]
        API["FastAPI Local API (apps/api/)"]
        SVC["Shared Services + Policy Engine (ecb/)"]
        BKP["Encrypted Backup Service (ecb/backup/ — AES-256-GCM)"]
    end

    subgraph Store["Sole Authoritative Local Store"]
        SURREAL["Local Persistent SurrealDB 2.7.0\n(rocksdb://, 127.0.0.1:8010, auth required)"]
    end

    subgraph DR["External Backup Destination (Optional / Offline-Safe)"]
        KEY["External Key File (~/.ecb/backup.key)\nNever uploaded, never committed"]
        GDRIVE["Google Drive (ECB-Backups folder)\nEncrypted .surql.enc + .manifest.json"]
    end

    AG --> MCP_S
    CG --> TUN
    TUN --> MCP_H
    CLI --> BKP
    MCP_S --> SVC
    MCP_H --> SVC
    API --> SVC
    SVC --> SURREAL
    MCP_H --> BKP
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
