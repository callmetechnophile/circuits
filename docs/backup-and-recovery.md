# ECB Backup and Disaster Recovery Guide

ECB backs up its local persistent SurrealDB instance using **consistent SurrealQL exports**, **SHA-256 integrity checksums**, and **authenticated AES-256-GCM encryption** (`surrealql+aes-256-gcm-v1`).

## Encryption Key Setup (One-Time)

Generate a 256-bit key stored strictly **outside** the repository and **outside** Google Drive:

```powershell
.\.venv\Scripts\python.exe scripts/ecb_backup.py init-key --key-file "$HOME\.ecb\backup.key"
```

Store a copy of this key in your offline password manager or hardware vault. **If the key is lost, encrypted backups cannot be decrypted.**

## Backup Manifest Schema

Every backup writes two immutable files (unique timestamped ID `ecb-YYYYMMDDTHHMMSSZ-<8hex>`):
- `<backup_id>.surql.enc` — AES-256-GCM ciphertext (`ECBBKP1\n` + 12-byte nonce + ciphertext + 16-byte tag, authenticated with `backup_id` as AAD).
- `<backup_id>.manifest.json` — contains `backup_id`, `created_at_utc`, `surrealdb_version`, `ecb_version`, `schema_version`, `export_filename`, `encrypted_filename`, `sha256_checksum`, `sha256_encrypted`, `export_size_bytes`, `encrypted_size_bytes`, `backup_format`, `table_counts`, and `verified`.

The plaintext `.surql` export is created inside a temporary directory and deleted before upload — **never uploaded to Google Drive**.

## Google Drive Integration Note

Antigravity connects to Google Drive via the installed **`gdrive` plugin CLI** (`antigravity-plugins-official/plugin/gdrive`), not a standalone MCP server. It requires signing in once via the Antigravity Plugins Manager.

> **Important (Antigravity Sandbox Boundary):** Antigravity injects Google OAuth2 credentials only into **direct bare `gdrive` CLI invocations** — not into nested child processes spawned by Python (`subprocess.run(["gdrive", ...])`). Therefore:
> - **Antigravity-triggered workflow (verified live):** Stage the encrypted backup + manifest locally (`scripts/ecb_backup.py --backend local create`), then upload/list/download ONLY `.surql.enc` and `.manifest.json` with direct bare `gdrive mutate upload` / `gdrive readonly ls` / `gdrive readonly download` commands.
> - **Direct Python `GDriveCliBackupStorage`:** Works when standalone `gdrive auth login` credentials or `GCLI_ACCESS_TOKEN` are configured outside the Antigravity sandbox.

When signed in, both workflows use strictly scoped subcommands:
- `gdrive readonly search`, `gdrive readonly ls`, `gdrive readonly download`
- `gdrive mutate mkdir`, `gdrive mutate upload`, `gdrive mutate trash` (never `empty-trash`)

Dedicated Drive folder: `ECB-Backups` (configurable via `ECB_BACKUP_GDRIVE_FOLDER`).

## Manual Backup Commands

```powershell
# Local staging backup (no internet required)
.\.venv\Scripts\python.exe scripts/ecb_backup.py --backend local create

# Google Drive encrypted backup (requires signed-in gdrive plugin)
.\.venv\Scripts\python.exe scripts/ecb_backup.py --backend gdrive create

# List backups
.\.venv\Scripts\python.exe scripts/ecb_backup.py --backend gdrive list

# Dry-run retention policy (never deletes the sole verified backup)
.\.venv\Scripts\python.exe scripts/ecb_backup.py --backend local retention
```

You can also invoke backups via ECB MCP tools (`backup_create`, `backup_list`, `backup_verify_restore`, `backup_retention`) or admin-only REST routes (`GET /api/v1/backups`, `POST /api/v1/backups`, `POST /api/v1/backups/{backup_id}/verify-restore`).

## Scheduled Backups

Unattended background scheduling is **not** automatically installed. On Windows, you can optionally schedule `scripts/ecb_backup.py --backend local create` (or `--backend gdrive create` if CLI auth is configured) via Windows Task Scheduler or Antigravity's `/schedule`.

## Disaster Recovery Procedure (Isolated Restore First)

**Never overwrite the active database during restore testing.**

1. Retrieve the selected `<backup_id>.manifest.json` and `<backup_id>.surql.enc`.
2. Run isolated verification restore:
   ```powershell
   .\.venv\Scripts\python.exe scripts/ecb_backup.py --backend gdrive verify-restore <backup_id> --search-query "your probe term"
   ```
   This verifies `sha256_encrypted`, decrypts using your local key, verifies `sha256_checksum`, imports into a **temporary isolated namespace/database** (`ecb_restore_<hex>`), verifies table counts, frozen/superseded decisions, audit event count, and BM25 search, then drops the temporary database.
3. **Only after explicit operator approval**, replace the active database by stopping ECB clients, taking a final local safety copy, importing the verified export into a fresh SurrealDB database/namespace, pointing `ECB_SURREALDB_DATABASE` to it (or swapping the volume after verification), and running `/ready` + `project_list` + `audit_query`.

## Known Backup Limitations (SurrealDB 2.7.0)

- Always pass an explicit **file path** to `surreal export` / `surreal import` (never stdout `-`), because `podman exec` merges ANSI `INFO` log lines that corrupt `.surql` syntax. `LocalSurrealManager` enforces this automatically.
- SurrealDB `2.7.0` container image is distroless (`no rm` binary); `LocalSurrealManager` reuses `/data/_ecb_export.surql` and `/data/_ecb_import.surql` safely inside the container volume.
- Unverified/interrupted uploads never write a `.manifest.json` commit marker, so `list_backups()` ignores incomplete uploads and keeps the previous known-good backup intact.
