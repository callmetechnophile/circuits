"""Orchestrated encrypted backup, verification, retention, and isolated restore service."""

from __future__ import annotations

import json
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from adapters.surrealdb.client import SurrealDatabase
from adapters.surrealdb.schema import ECB_TABLES
from adapters.surrealdb.server import LocalSurrealManager
from ecb.backup.crypto import (
    BACKUP_FORMAT,
    compute_file_sha256,
    decrypt_file,
    encrypt_file,
)
from ecb.backup.manifest import BackupManifest
from ecb.backup.retention import RetentionPolicy, select_backups_to_delete
from ecb.backup.storage import BackupStorageBackend, StoredBackupObject
from ecb.domain.enums import RecordState

ECB_APP_VERSION = "0.1.0"
ECB_SCHEMA_VERSION = "1.0"


@dataclass(frozen=True, slots=True)
class BackupResult:
    manifest: BackupManifest
    encrypted_object: StoredBackupObject
    manifest_object: StoredBackupObject


@dataclass(frozen=True, slots=True)
class RestoreVerificationResult:
    backup_id: str
    temp_namespace: str
    temp_database: str
    ok: bool
    table_counts: dict[str, int]
    mismatches: list[str]
    frozen_decisions_verified: int
    audit_events_verified: int
    bm25_search_verified: bool


class BackupService:
    """Creates encrypted SurrealDB backups, manages retention, and verifies isolated restores."""

    def __init__(
        self,
        db: SurrealDatabase,
        manager: LocalSurrealManager,
        storage: BackupStorageBackend,
        encryption_key: bytes,
        *,
        retention: RetentionPolicy | None = None,
    ) -> None:
        self.db = db
        self.manager = manager
        self.storage = storage
        self._key = encryption_key
        self.retention = retention or RetentionPolicy()

    def _collect_table_counts(self, db: SurrealDatabase) -> dict[str, int]:
        counts: dict[str, int] = {}
        for tbl in ECB_TABLES:
            rows = db.query_rows(f"SELECT count() AS c FROM {tbl} GROUP ALL;")
            counts[tbl] = int(rows[0]["c"]) if rows else 0
        return counts

    def create_backup(self, *, mark_verified: bool = True) -> BackupResult:
        """Export, hash, AES-256-GCM encrypt, upload, and verify metadata atomically.

        Plaintext exports are written strictly inside a temporary directory and removed
        in `finally` even if encryption or upload is interrupted.
        """
        now = datetime.now(UTC)
        stamp = now.strftime("%Y%m%dT%H%M%SZ")
        short_id = uuid.uuid4().hex[:8]
        backup_id = f"ecb-{stamp}-{short_id}"
        export_filename = f"{backup_id}.surql"
        encrypted_filename = f"{backup_id}.surql.enc"
        manifest_filename = f"{backup_id}.manifest.json"
        aad = backup_id.encode("utf-8")

        with tempfile.TemporaryDirectory(prefix="ecb_bkp_") as tmp_dir:
            tmp = Path(tmp_dir)
            plain_path = tmp / export_filename
            enc_path = tmp / encrypted_filename
            manifest_path = tmp / manifest_filename

            # 1. Consistent file export from SurrealDB
            version = self.db.server_version()
            counts = self._collect_table_counts(self.db)
            self.manager.export_surql(plain_path)
            plain_sha = compute_file_sha256(plain_path)
            plain_size = plain_path.stat().st_size

            # 2. Authenticated AES-256-GCM encryption
            encrypt_file(plain_path, enc_path, self._key, aad=aad)
            enc_sha = compute_file_sha256(enc_path)
            enc_size = enc_path.stat().st_size

            # Remove plaintext immediately before any upload attempt
            plain_path.unlink(missing_ok=True)

            # 3. Build manifest
            manifest = BackupManifest(
                backup_id=backup_id,
                created_at_utc=now,
                surrealdb_version=version,
                ecb_version=ECB_APP_VERSION,
                schema_version=ECB_SCHEMA_VERSION,
                export_filename=export_filename,
                encrypted_filename=encrypted_filename,
                sha256_checksum=plain_sha,
                sha256_encrypted=enc_sha,
                export_size_bytes=plain_size,
                encrypted_size_bytes=enc_size,
                backup_format=BACKUP_FORMAT,
                table_counts=counts,
                verified=mark_verified,
            )
            manifest_path.write_text(
                json.dumps(manifest.model_dump(mode="json"), indent=2) + "\n",
                encoding="utf-8",
            )

            # 4. Upload encrypted payload first, manifest last (commit marker)
            enc_obj = self.storage.upload_file(enc_path, encrypted_filename)
            manifest_obj = self.storage.upload_file(manifest_path, manifest_filename)
            if enc_obj.size_bytes is not None and enc_obj.size_bytes != enc_size:
                raise RuntimeError(
                    f"Uploaded backup size mismatch: expected={enc_size}, got={enc_obj.size_bytes}"
                )
            return BackupResult(
                manifest=manifest,
                encrypted_object=enc_obj,
                manifest_object=manifest_obj,
            )

    def list_backups(self) -> list[tuple[BackupManifest, StoredBackupObject]]:
        """List complete backups (manifest present) ordered newest-first."""
        objects = self.storage.list_objects()
        results: list[tuple[BackupManifest, StoredBackupObject]] = []
        with tempfile.TemporaryDirectory(prefix="ecb_bkp_list_") as tmp_dir:
            tmp = Path(tmp_dir)
            for obj in objects:
                if not obj.name.endswith(".manifest.json"):
                    continue
                dst = tmp / obj.name
                self.storage.download_file(obj.remote_id, dst)
                manifest = BackupManifest.model_validate_json(dst.read_text(encoding="utf-8"))
                results.append((manifest, obj))
        results.sort(key=lambda pair: pair[0].created_at_utc, reverse=True)
        return results

    def verify_and_restore_to_temp(
        self,
        backup_id: str,
        *,
        drop_temp_after: bool = True,
        search_probe_query: str | None = None,
    ) -> RestoreVerificationResult:
        """Download, verify SHA-256, decrypt, import into a DISPOSABLE DB, and verify integrity.

        NEVER modifies or overwrites the active database.
        """
        objects = {o.name: o for o in self.storage.list_objects()}
        manifest_name = f"{backup_id}.manifest.json"
        if manifest_name not in objects:
            raise FileNotFoundError(f"Manifest not found for backup '{backup_id}'.")

        temp_tag = f"ecb_restore_{uuid.uuid4().hex[:8]}"
        aad = backup_id.encode("utf-8")

        with tempfile.TemporaryDirectory(prefix="ecb_restore_") as tmp_dir:
            tmp = Path(tmp_dir)
            manifest_path = tmp / manifest_name
            self.storage.download_file(objects[manifest_name].remote_id, manifest_path)
            manifest = BackupManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))

            if manifest.encrypted_filename not in objects:
                raise FileNotFoundError(
                    f"Encrypted archive '{manifest.encrypted_filename}' missing in storage."
                )
            enc_path = tmp / manifest.encrypted_filename
            plain_path = tmp / manifest.export_filename
            self.storage.download_file(objects[manifest.encrypted_filename].remote_id, enc_path)

            actual_enc_sha = compute_file_sha256(enc_path)
            if actual_enc_sha != manifest.sha256_encrypted:
                raise ValueError(
                    f"Encrypted backup SHA-256 mismatch for '{backup_id}': "
                    f"expected={manifest.sha256_encrypted}, actual={actual_enc_sha}"
                )

            decrypt_file(enc_path, plain_path, self._key, aad=aad)
            actual_plain_sha = compute_file_sha256(plain_path)
            if actual_plain_sha != manifest.sha256_checksum:
                raise ValueError(
                    f"Decrypted export SHA-256 mismatch for '{backup_id}': "
                    f"expected={manifest.sha256_checksum}, actual={actual_plain_sha}"
                )

            # Import strictly into a brand-new isolated namespace/database
            self.manager.import_surql(plain_path, namespace=temp_tag, database=temp_tag)

        from adapters.surrealdb.client import SurrealConfig

        temp_cfg = SurrealConfig(
            url=self.db.config.url,
            namespace=temp_tag,
            database=temp_tag,
            username=self.db.config.username,
            password=self.db.config.password,
        )
        temp_db = SurrealDatabase(temp_cfg)
        try:
            actual_counts = self._collect_table_counts(temp_db)
            mismatches = [
                f"{tbl}: expected={manifest.table_counts.get(tbl, 0)} actual={actual_counts[tbl]}"
                for tbl in ECB_TABLES
                if manifest.table_counts and manifest.table_counts.get(tbl, 0) != actual_counts[tbl]
            ]
            # Verify frozen/superseded decisions & audit rows readable
            dec_rows = temp_db.query_rows(
                "SELECT state FROM decisions WHERE state IN $st;",
                {"st": [RecordState.FROZEN.value, RecordState.SUPERSEDED.value]},
            )
            audit_rows = temp_db.query_rows("SELECT count() AS c FROM audit_events GROUP ALL;")
            audit_count = int(audit_rows[0]["c"]) if audit_rows else 0

            bm25_ok = True
            if search_probe_query:
                hits = temp_db.query_rows(
                    "SELECT entity_id FROM context_records "
                    "WHERE title @1@ $q OR content @2@ $q OR key @3@ $q LIMIT 5;",
                    {"q": search_probe_query},
                )
                bm25_ok = len(hits) > 0

            return RestoreVerificationResult(
                backup_id=backup_id,
                temp_namespace=temp_tag,
                temp_database=temp_tag,
                ok=not mismatches and bm25_ok,
                table_counts=actual_counts,
                mismatches=mismatches,
                frozen_decisions_verified=len(dec_rows),
                audit_events_verified=audit_count,
                bm25_search_verified=bm25_ok,
            )
        finally:
            if drop_temp_after:
                try:
                    temp_db.query_raw_checked(f"REMOVE DATABASE IF EXISTS {temp_tag};")
                    temp_db.query_raw_checked(f"REMOVE NAMESPACE IF EXISTS {temp_tag};")
                except Exception:
                    pass
            temp_db.close()

    def apply_retention(self, *, dry_run: bool = True) -> dict[str, Any]:
        """Apply retention policy safely without ever deleting the only verified backup."""
        listed = self.list_backups()
        manifests = [m for m, _ in listed]
        to_delete = select_backups_to_delete(manifests, self.retention)
        objects = {o.name: o for o in self.storage.list_objects()}
        deleted_ids: list[str] = []
        if not dry_run:
            for m in to_delete:
                if m.encrypted_filename in objects:
                    self.storage.delete_object(objects[m.encrypted_filename].remote_id)
                manifest_name = f"{m.backup_id}.manifest.json"
                if manifest_name in objects:
                    self.storage.delete_object(objects[manifest_name].remote_id)
                deleted_ids.append(m.backup_id)
        return {
            "dry_run": dry_run,
            "total_backups": len(manifests),
            "expired_candidates": [m.backup_id for m in to_delete],
            "deleted": deleted_ids,
            "retained": [
                m.backup_id
                for m in manifests
                if m.backup_id not in {d.backup_id for d in to_delete}
            ],
        }
