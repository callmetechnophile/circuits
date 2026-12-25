# ECB V0.1 Operations & Readiness Guide

## Operational Endpoints

- `GET /health` — unauthenticated liveness check returning `{"status": "ok", "service": "ecb", "node_mode": "..."}`.
- `GET /ready` — unauthenticated DB readiness check (`200` when `SELECT 1` succeeds, `503` otherwise).
- `GET /api/v1/sync/status` — queue counts (`PENDING`, `RETRYING`, `ACKNOWLEDGED`, `CONFLICT`, `DEAD_LETTER`), open conflicts, and recent failure excerpts.
- `GET /api/v1/projects/{project_id}/state` — aggregated engineering state across specs, decisions, handoffs, reports, tests, experiments, and conflicts.

## Structured Logging & Observability

All logs emit single-line JSON (when `ECB_LOG_JSON=true`) containing `timestamp`, `level`, `logger`, `message`, and applicable fields from `request_id`, `event_id`, `project_id`, `client_id`, `operation`, `result`, and `duration_ms`. Secret keys and token patterns are automatically redacted.

## Security Controls

- Per-client API keys stored strictly as SHA-256 hashes; verified in constant time (`hmac.compare_digest`).
- Immediate revocation via `AuthService.revoke_credential()` or `POST /api/v1/admin/credentials/{client_id}/revoke`.
- Project isolation enforced server-side on every query and mutation.
- Deterministic policy engine (`ecb/policies/engine.py`) restricts `READER` to reads, allows `AGENT` autonomous evidence/handoff/DRAFT-spec writes, reserves `APPROVED`/`FROZEN`/`ARCHIVED`/`SUPERSEDE` to `MAINTAINER`/`ADMIN`, and blocks in-place edits of frozen records.
- Sliding-window HTTP rate limiting (`ECB_RATE_LIMIT_PER_MINUTE`, HTTP `429`) and request size limit (`ECB_REQUEST_MAX_BYTES`, HTTP `413`).
- **Shell execution is explicitly NOT implemented in V0.1.** `git_commit_lookup` queries recorded ECB provenance instead of spawning shell subprocesses.

## Backup & Restore

- **SQLite (verified in M6 test suite):** Online backup via Python `sqlite3.Connection.backup()`, integrity check via `PRAGMA integrity_check`, atomic restore while stopped (remove stale `-wal`/`-shm` files).
- **PostgreSQL (documented, not executed locally):** Use `pg_dump --format=custom` and `pg_restore --clean --if-exists`.

## Container Deployment

```bash
docker build -f deployment/docker/Dockerfile -t ecb:0.1.0 .
docker run --rm -p 8000:8000 --env-file .env ecb:0.1.0
```

Terminate TLS at a reverse proxy/ingress and set `ECB_ALLOWED_HOSTS` to your external hostname.

## V0.1 Known Limitations & Deferred Features

- **Live PostgreSQL execution:** NOT RUN (no PostgreSQL server or running Docker daemon locally).
- **Live Antigravity desktop UI reload:** NOT VERIFIED (setup tool was tested in dry-run and temp files without mutating live `~/.gemini/antigravity/mcp_config.json`).
- **Live GitHub push/PR & ChatGPT GitHub integration:** NOT RUN (verified with mocked HTTP transport; ChatGPT native custom MCP support varies by plan).
- **Semantic/vector search:** Deferred per `BUILD.md` §2.
- **Interactive `git_diff` over local working trees:** Intentionally omitted from V0.1 to honor the zero-shell-execution constraint.
