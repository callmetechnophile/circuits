"""CLI tool for encrypted ECB local SurrealDB backups, retention, and isolated restore checks."""

from __future__ import annotations

import argparse
import dataclasses
import json
from pathlib import Path

from adapters.surrealdb import SurrealConfig, SurrealDatabase
from adapters.surrealdb.server import LocalSurrealManager, LocalSurrealServerSpec
from ecb.backup import (
    BackupService,
    BackupStorageBackend,
    GDriveCliBackupStorage,
    LocalDirectoryBackupStorage,
    RetentionPolicy,
    load_or_create_key,
)
from ecb.config import Settings


def _build_service(settings: Settings, *, backend: str, local_dir: Path | None) -> BackupService:
    spec = LocalSurrealServerSpec(
        url=settings.surrealdb_url,
        namespace=settings.surrealdb_namespace,
        database=settings.surrealdb_database,
        username=settings.surrealdb_username,
        password=settings.surrealdb_password,
        container_name=settings.surrealdb_container_name,
        volume_name=settings.surrealdb_volume_name,
        data_dir=settings.surrealdb_data_dir,
    )
    db = SurrealDatabase(
        SurrealConfig(
            url=settings.surrealdb_url,
            namespace=settings.surrealdb_namespace,
            database=settings.surrealdb_database,
            username=settings.surrealdb_username,
            password=settings.surrealdb_password,
        )
    )
    manager = LocalSurrealManager(spec)
    key = load_or_create_key(
        key_b64=settings.backup_key_b64,
        key_file=Path(settings.backup_key_file),
        create_if_missing=False,
    )
    storage: BackupStorageBackend
    if backend == "gdrive":
        storage = GDriveCliBackupStorage(
            folder_name=settings.backup_gdrive_folder,
            folder_id=settings.backup_gdrive_folder_id or None,
        )
    else:
        storage = LocalDirectoryBackupStorage(local_dir or Path(settings.backup_local_dir))
    retention = RetentionPolicy(
        keep_last_n=settings.backup_keep_last_n,
        keep_daily=settings.backup_keep_daily,
        keep_weekly=settings.backup_keep_weekly,
    )
    return BackupService(db, manager, storage, key, retention=retention)


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage encrypted ECB SurrealDB backups.")
    parser.add_argument("--backend", choices=["local", "gdrive"], default="local")
    parser.add_argument("--local-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("create", help="Create encrypted backup and upload manifest.")
    sub.add_parser("list", help="List available backups.")
    p_verify = sub.add_parser("verify-restore", help="Restore into an isolated temp DB & verify.")
    p_verify.add_argument("backup_id")
    p_verify.add_argument("--search-query", default=None)
    p_ret = sub.add_parser("retention", help="Apply retention policy (default: dry-run).")
    p_ret.add_argument("--apply", action="store_true")
    p_init = sub.add_parser("init-key", help="Generate external AES-256 backup key file.")
    p_init.add_argument("--key-file", type=Path, default=None)
    args = parser.parse_args()

    settings = Settings()
    if args.command == "init-key":
        target = args.key_file or Path(settings.backup_key_file)
        load_or_create_key(key_file=target, create_if_missing=True)
        print(json.dumps({"key_file": str(target), "created": True}))
        return

    svc = _build_service(settings, backend=args.backend, local_dir=args.local_dir)
    try:
        if args.command == "create":
            res = svc.create_backup()
            print(json.dumps(res.manifest.model_dump(mode="json"), indent=2))
        elif args.command == "list":
            items = [m.model_dump(mode="json") for m, _ in svc.list_backups()]
            print(json.dumps({"backups": items}, indent=2))
        elif args.command == "verify-restore":
            ver = svc.verify_and_restore_to_temp(
                args.backup_id, search_probe_query=args.search_query
            )
            print(json.dumps(dataclasses.asdict(ver), indent=2))
            raise SystemExit(0 if ver.ok else 1)
        elif args.command == "retention":
            out = svc.apply_retention(dry_run=not args.apply)
            print(json.dumps(out, indent=2))
    finally:
        svc.db.close()


if __name__ == "__main__":
    main()
