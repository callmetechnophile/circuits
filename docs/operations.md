# ECB Operations Guide (Local-First SurrealDB)

## Operational Endpoints (Local Loopback Only)

- `GET /health` — `{"status": "ok", "service": "ecb", "mode": "local-only", "database": "surrealdb"}`.
- `GET /ready` — `{"status": "ready", "database": "ok", "backend": "surrealdb"}` (`503` when SurrealDB is unreachable).
- `GET /api/v1/sync/status` — historical provenance counts with `"mode": "local-only", "cloud_sync_retired": true`.
- `GET /api/v1/backups`, `POST /api/v1/backups`, `POST /api/v1/backups/{id}/verify-restore` — admin-only encrypted backup and isolated restore endpoints.
- **Retired endpoints:** `POST /api/v1/sync/ingest` and `POST /api/v1/sync/trigger` are removed.

## Container Deployment

`deployment/docker/Dockerfile` packages the local-first ECB FastAPI/MCP server with no PostgreSQL or Alembic dependencies. Bind published ports to `127.0.0.1` only.

## Backup, Restore & Crash Recovery

- See [`docs/backup-and-recovery.md`](backup-and-recovery.md) for AES-256-GCM encrypted backup creation, retention rules, Google Drive CLI workflow, and isolated restore testing.
- RocksDB crash recovery verified live via abrupt `SIGKILL` + restart of `ecb-surreal-local` (`ecb-surreal-local-vol`) with zero data loss and identical SHA-256 checksums across all 15 collections.

## Known Limitations

- **Google Drive sign-in:** Live Drive upload/download requires signing in once to the installed Antigravity `gdrive` plugin (`antigravity-plugins-official/plugin/gdrive`).
- **BM25 multi-field planner (SurrealDB 2.7.0):** At 10k synthetic records, `OR` across 3 BM25 indexes triggers `Iterate Table` (~239–262 ms p50). See `ecb/migration-surrealdb-report.md`.
- **Unattended backup scheduling:** Not auto-installed; configure Windows Task Scheduler or Antigravity `/schedule` invoking `scripts/ecb_backup.py`.
- **Zero shell execution:** `git_commit_lookup` reads recorded ECB provenance only.
