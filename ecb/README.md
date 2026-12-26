# ECB — Engineering Context Bridge (Local-First SurrealDB)

ECB is a persistent, versioned, auditable engineering context layer built with Python, FastAPI, the official MCP Python SDK, and a **single local persistent SurrealDB instance** (`rocksdb://`, loopback-only) with **AES-256-GCM encrypted Google Drive backups**.

> Cloud database synchronization, PostgreSQL, SQLAlchemy, and Alembic are **retired** on branch `feature/ecb-local-surrealdb` (preserved historically on `main` and `feature/ecb-surrealdb-v0.1`).

## Documentation

- **Architecture:** [`docs/architecture.md`](../docs/architecture.md)
- **Setup & migration:** [`docs/setup.md`](../docs/setup.md)
- **Data model:** [`docs/data-model.md`](../docs/data-model.md)
- **Backup & disaster recovery:** [`docs/backup-and-recovery.md`](../docs/backup-and-recovery.md)
- **Security model:** [`docs/security.md`](../docs/security.md)
- **Operations:** [`docs/operations.md`](../docs/operations.md)
- **Master spec:** [`BUILD.md`](BUILD.md)
- **Migration report (Local SurrealDB + Drive Backup):** [`migration-local-surrealdb-report.md`](migration-local-surrealdb-report.md)
- **Historical reports (preserved unchanged):** `output-v1.md`–`output-v6.md`, `migration-surrealdb-report.md`
