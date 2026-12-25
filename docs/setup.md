# ECB Setup Guide

## Prerequisites

- Python 3.11+ (verified with Python 3.14.11)
- Optional: SurrealDB 2.x (verified live with `2.7.0`) for the cloud authoritative node (SQLite works out of the box for local nodes)
- Optional: PostgreSQL 15+ (verified live with `16-alpine`) for legacy/rollback cloud mode or migration source

## Local Development Setup

```powershell
# Use D:\Packages\pip as cache on Windows per workspace storage policy
$env:PIP_CACHE_DIR = "D:\Packages\pip"

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,postgres,surrealdb]"
Copy-Item .env.example .env
```

## Database Initialization

### Local Node (SQLite)

```powershell
# Run Alembic migrations against configured ECB_DATABASE_URL (defaults to SQLite .ecb/ecb_local.db)
.\.venv\Scripts\alembic.exe upgrade head
```

Programmatic initialization:

```python
from adapters.sqlite import init_sqlite_database
engine = init_sqlite_database("sqlite:///./.ecb/ecb_local.db")
```

### Cloud Node (SurrealDB — primary on `feature/ecb-surrealdb-v0.1`)

```powershell
$env:ECB_NODE_MODE = "cloud"
$env:ECB_CLOUD_DATABASE_BACKEND = "surrealdb"
$env:ECB_SURREALDB_URL = "ws://127.0.0.1:8000/rpc"
$env:ECB_SURREALDB_NAMESPACE = "ecb"
$env:ECB_SURREALDB_DATABASE = "ecb"
$env:ECB_SURREALDB_USERNAME = "CHANGE_ME"
$env:ECB_SURREALDB_PASSWORD = "CHANGE_ME"
.\.venv\Scripts\python.exe -m apps.api.main
```

SurrealDB tables, unique indexes, and BM25 analyzers are applied idempotently at startup via `apply_surrealdb_schema()`.

### PostgreSQL -> SurrealDB Migration Utility

```powershell
# Dry-run (default; read-only source, zero target writes)
.\.venv\Scripts\python.exe scripts/migrate_pg_to_surreal.py `
  --source-url "postgresql+psycopg://ecb_user:CHANGE_ME@localhost:5432/ecb" `
  --surreal-url "ws://127.0.0.1:8000/rpc" `
  --namespace ecb --database ecb `
  --username CHANGE_ME --password CHANGE_ME

# Execute idempotent migration and save JSON report
.\.venv\Scripts\python.exe scripts/migrate_pg_to_surreal.py `
  --source-url "postgresql+psycopg://ecb_user:CHANGE_ME@localhost:5432/ecb" `
  --surreal-url "ws://127.0.0.1:8000/rpc" `
  --namespace ecb --database ecb `
  --username CHANGE_ME --password CHANGE_ME `
  --apply --report-path migration-report.json
```

### Legacy / Rollback Cloud Node (PostgreSQL)

```powershell
$env:ECB_NODE_MODE = "cloud"
$env:ECB_CLOUD_DATABASE_BACKEND = "postgresql"
$env:ECB_DATABASE_URL = "postgresql+psycopg://ecb_user:CHANGE_ME@localhost:5432/ecb"
.\.venv\Scripts\alembic.exe upgrade head
```

## Verification Commands

```powershell
.\.venv\Scripts\pytest.exe
.\.venv\Scripts\ruff.exe check ecb adapters apps contracts scripts tests
.\.venv\Scripts\mypy.exe ecb adapters apps contracts scripts
```

To enable live cloud backend integration tests:
- SurrealDB: set `ECB_TEST_SURREALDB_URL` (plus optional `ECB_TEST_SURREALDB_USERNAME`, `ECB_TEST_SURREALDB_PASSWORD`). Each test creates and deletes a unique disposable namespace/database.
- PostgreSQL: set `ECB_TEST_POSTGRES_URL` pointing to a disposable test database.

## Never Commit Secrets

- Keep real API keys, tokens, and database URLs inside `.env` (gitignored).
- Only placeholders live in `.env.example`.
