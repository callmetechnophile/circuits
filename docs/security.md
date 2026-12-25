# ECB Security Model (Local-First SurrealDB)

## Network & Exposure Controls

- **Loopback-only database binding:** `LocalSurrealManager` explicitly rejects non-loopback hosts (`127.0.0.1`, `localhost`, `::1` only). SurrealDB is never exposed to external network interfaces by default.
- **Local FastAPI binding:** Defaults to `ECB_API_HOST=127.0.0.1` with explicit `ECB_ALLOWED_HOSTS`.
- **Database authentication:** Local SurrealDB requires `ECB_SURREALDB_USERNAME` and `ECB_SURREALDB_PASSWORD`. Credentials are never logged (`SurrealConfig.__repr__` redacts passwords).

## Backup Encryption & Key Separation

- Exports are encrypted before upload using **AES-256-GCM** (`cryptography.hazmat.primitives.ciphers.aead.AESGCM`) with a fresh random 96-bit nonce per backup and the `backup_id` bound as authenticated associated data (AAD).
- Any bit flip, truncation, wrong key, or wrong `backup_id` fails authentication before import.
- Encryption keys live outside the repository and outside Google Drive (default `~/.ecb/backup.key`, mode `0600` on POSIX).
- Plaintext `.surql` exports are created strictly in temporary directories and deleted before upload.

## Application Authorization & Integrity

- **Zero shell execution** in ECB MCP tools and HTTP API (`git_commit_lookup` reads recorded provenance only).
- **Deterministic policy engine (`ecb/policies/engine.py`):** enforces project isolation, role boundaries (`READER`, `AGENT`, `MAINTAINER`, `ADMIN`), and frozen-decision immutability server-side.
- **Admin-only backup operations:** `backup_create`, `backup_list`, `backup_verify_restore`, `backup_retention`, and `/api/v1/backups*` require `is_admin=True` (HTTP `403` otherwise).
- **Credential hashing:** Per-client API keys are stored strictly as SHA-256 hashes, verified via `hmac.compare_digest`, and revocable immediately.
- **Log redaction:** Structured JSON logs automatically redact sensitive keys and token patterns.
- **Google Drive safety:** `GDriveCliBackupStorage` never reads OAuth tokens directly, never overwrites existing backup objects, never uploads unencrypted exports or keys, and never calls `empty-trash`.
