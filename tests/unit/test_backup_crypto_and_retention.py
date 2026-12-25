"""Unit tests for AES-256-GCM backup encryption, manifest validation, retention, & Drive CLI."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

from ecb.backup import (
    BACKUP_FORMAT,
    BackupManifest,
    GDriveCliBackupStorage,
    LocalDirectoryBackupStorage,
    RetentionPolicy,
    decrypt_bytes,
    encrypt_bytes,
    generate_backup_key_b64,
    load_or_create_key,
    select_backups_to_delete,
)


def _mk_manifest(backup_id: str, days_ago: int, *, verified: bool = True) -> BackupManifest:
    return BackupManifest(
        backup_id=backup_id,
        created_at_utc=datetime.now(UTC) - timedelta(days=days_ago),
        surrealdb_version="surrealdb-2.7.0",
        ecb_version="0.1.0",
        schema_version="1.0",
        export_filename=f"{backup_id}.surql",
        encrypted_filename=f"{backup_id}.surql.enc",
        sha256_checksum="a" * 64,
        sha256_encrypted="b" * 64,
        export_size_bytes=123,
        encrypted_size_bytes=159,
        backup_format=BACKUP_FORMAT,
        verified=verified,
    )


def test_aes_256_gcm_roundtrip_and_tamper_rejection(tmp_path: Path) -> None:
    key_file = tmp_path / "external" / "backup.key"
    key = load_or_create_key(key_file=key_file, create_if_missing=True)
    assert len(key) == 32
    assert load_or_create_key(key_file=key_file) == key

    plaintext = b"DEFINE TABLE projects SCHEMALESS;\nINSERT [{slug:'ecb'}];\n"
    aad = b"ecb-20261226T000000Z-12345678"
    enc = encrypt_bytes(plaintext, key, aad=aad)
    assert enc != plaintext
    assert b"projects" not in enc
    assert decrypt_bytes(enc, key, aad=aad) == plaintext

    # Wrong AAD fails authentication
    with pytest.raises(ValueError, match="authentication tag mismatch"):
        decrypt_bytes(enc, key, aad=b"wrong-backup-id")

    # Wrong key fails authentication
    other_key = load_or_create_key(key_b64=generate_backup_key_b64())
    with pytest.raises(ValueError, match="authentication tag mismatch"):
        decrypt_bytes(enc, other_key, aad=aad)

    # Single bit flip in ciphertext fails authentication
    tampered = bytearray(enc)
    tampered[-1] ^= 0x01
    with pytest.raises(ValueError, match="authentication tag mismatch"):
        decrypt_bytes(bytes(tampered), key, aad=aad)

    # Truncated / bad header rejected
    with pytest.raises(ValueError, match="Invalid encrypted backup envelope"):
        decrypt_bytes(b"NOT_A_BACKUP", key)


def test_retention_policy_never_deletes_sole_verified_backup() -> None:
    policy = RetentionPolicy(keep_last_n=1, keep_daily=0, keep_weekly=0)
    only_one = [_mk_manifest("b-only", 30, verified=True)]
    assert select_backups_to_delete(only_one, policy) == []

    none_verified = [
        _mk_manifest("b-u1", 30, verified=False),
        _mk_manifest("b-u2", 20, verified=False),
    ]
    assert select_backups_to_delete(none_verified, policy) == []

    # With 5 backups spread over 50 days, keep_last_n=2, keep_daily=0, keep_weekly=0 keeps newest 2
    many = [_mk_manifest(f"b-{i}", i * 10, verified=True) for i in range(5)]
    expired = select_backups_to_delete(
        many, RetentionPolicy(keep_last_n=2, keep_daily=0, keep_weekly=0)
    )
    assert {m.backup_id for m in expired} == {"b-2", "b-3", "b-4"}


def test_local_storage_refuses_overwrite(tmp_path: Path) -> None:
    storage = LocalDirectoryBackupStorage(tmp_path / "store")
    src = tmp_path / "sample.enc"
    src.write_bytes(b"encrypted-data-v1")
    first = storage.upload_file(src, "backup-1.surql.enc")
    assert first.size_bytes == len(b"encrypted-data-v1")
    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        storage.upload_file(src, "backup-1.surql.enc")


def test_gdrive_cli_storage_uses_readonly_and_mutate_commands(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def _fake_run(cmd: list[str], capture_output: bool, text: bool, check: bool):
        calls.append(cmd)
        if "search" in cmd:
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps([{"id": "fld-123", "name": "ECB-Backups"}]), stderr=""
            )
        if "ls" in cmd:
            # First ls before upload -> empty; second ls after upload -> uploaded object
            uploaded = any("upload" in c for c in calls)
            rows = [{"id": "file-99", "name": "b1.surql.enc", "size": "16"}] if uploaded else []
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(rows), stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")

    src = tmp_path / "b1.surql.enc"
    src.write_bytes(b"0123456789abcdef")

    with (
        patch("shutil.which", return_value="gdrive"),
        patch("subprocess.run", side_effect=_fake_run),
    ):
        gdrive = GDriveCliBackupStorage(folder_name="ECB-Backups")
        obj = gdrive.upload_file(src, "b1.surql.enc")
        assert obj.remote_id == "file-99"
        assert obj.size_bytes == 16
        assert any(c[:3] == ["gdrive", "mutate", "upload"] and "--parent" in c for c in calls)
        assert not any("empty-trash" in c for c in calls)
