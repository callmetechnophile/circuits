# ECB Setup Guide (Local-First SurrealDB)

## Prerequisites

- Python 3.11+ (verified with Python 3.14.11)
- Local SurrealDB 2.x (verified live with `surrealdb-2.7.0` via rootless WSL Podman or native `surreal` binary on `PATH`)
- Optional for Google Drive backup: Antigravity `gdrive` plugin installed and signed in

## Install

```powershell
$env:PIP_CACHE_DIR = "D:\Packages\pip"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Core dependencies include `surrealdb>=2.0,<3` and `cryptography>=42,<52`. PostgreSQL, SQLAlchemy, and Alembic are **not** required.

## Initialize Local Persistent SurrealDB

Start the persistent RocksDB-backed container bound strictly to loopback (`127.0.0.1:8010`):

```powershell
wsl -d Debian -e sh -c "podman --cgroup-manager=cgroupfs volume create ecb-surreal-local-vol; podman --cgroup-manager=cgroupfs run --rm --user 0 -v ecb-surreal-local-vol:/data --entrypoint /bin/sh docker.io/library/postgres:16-alpine -c 'chown 65532:65532 /data && chmod 0777 /data'"
wsl -d Debian -e sh -c "exec podman --cgroup-manager=cgroupfs run --rm --name ecb-surreal-local -v ecb-surreal-local-vol:/data -p 127.0.0.1:8010:8000 docker.io/surrealdb/surrealdb:v2 start --user ecb_local --pass CHANGE_ME --bind 0.0.0.0:8000 rocksdb:///data/ecb.db"
```

Schema tables, unique indexes, and the `ecb_en` BM25 English analyzer are applied idempotently at startup via `apply_surrealdb_schema()`.

## Migrate Existing Local SQLite Data (One-Time, Read-Only Source)

```powershell
# Dry-run first (default)
.\.venv\Scripts\python.exe scripts/migrate_sqlite_to_surreal.py --sqlite-path .ecb/ecb_local.db

# Apply idempotently and save JSON report
.\.venv\Scripts\python.exe scripts/migrate_sqlite_to_surreal.py --sqlite-path .ecb/ecb_local.db --apply --report-path .ecb/sqlite_migration.json
```

## Configure Antigravity MCP

```powershell
.\.venv\Scripts\python.exe scripts/configure_antigravity_mcp.py --surreal-url ws://127.0.0.1:8010/rpc --namespace ecb --database ecb
```

Add `--apply --replace-existing` only after reviewing the dry-run JSON output (automatic timestamped backup is created).

## Generate Backup Encryption Key

```powershell
.\.venv\Scripts\python.exe scripts/ecb_backup.py init-key --key-file "$HOME\.ecb\backup.key"
```

## Verification

```powershell
.\.venv\Scripts\ruff.exe check ecb adapters apps contracts scripts tests
.\.venv\Scripts\mypy.exe ecb adapters apps contracts scripts
.\.venv\Scripts\pytest.exe -v
```
