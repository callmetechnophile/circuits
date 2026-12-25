# ECB Setup Guide

## Prerequisites

- Python 3.11+ (verified with Python 3.14.11)
- Optional: PostgreSQL 15+ for the cloud authoritative node (SQLite works out of the box for local nodes)

## Local Development Setup

```powershell
# Use D:\Packages\pip as cache on Windows per workspace storage policy
$env:PIP_CACHE_DIR = "D:\Packages\pip"

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,postgres]"
Copy-Item .env.example .env
```

## Database Initialization (Migrations)

```powershell
# Run Alembic migrations against configured ECB_DATABASE_URL (defaults to SQLite .ecb/ecb_local.db)
.\.venv\Scripts\alembic.exe upgrade head
```

Programmatic initialization:

```python
from adapters.sqlite import init_sqlite_database
engine = init_sqlite_database("sqlite:///./.ecb/ecb_local.db")
```

For PostgreSQL:

```powershell
$env:ECB_DATABASE_URL = "postgresql+psycopg://ecb_user:CHANGE_ME@localhost:5432/ecb"
.\.venv\Scripts\alembic.exe upgrade head
```

## Verification Commands

```powershell
.\.venv\Scripts\pytest.exe
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe ecb adapters apps contracts
```

## Never Commit Secrets

- Keep real API keys, tokens, and database URLs inside `.env` (gitignored).
- Only placeholders live in `.env.example`.
