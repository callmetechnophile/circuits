"""CLI wrapper for read-only SQLite -> local persistent SurrealDB migration."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from adapters.surrealdb import SurrealConfig, SurrealDatabase
from adapters.surrealdb.sqlite_migrator import migrate_sqlite_to_surrealdb


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Migrate existing ECB SQLite data (read-only) to local SurrealDB."
    )
    parser.add_argument("--sqlite-path", type=Path, default=Path(".ecb/ecb_local.db"))
    parser.add_argument(
        "--surreal-url", default=os.environ.get("ECB_SURREALDB_URL", "ws://127.0.0.1:8010/rpc")
    )
    parser.add_argument("--namespace", default=os.environ.get("ECB_SURREALDB_NAMESPACE", "ecb"))
    parser.add_argument("--database", default=os.environ.get("ECB_SURREALDB_DATABASE", "ecb"))
    parser.add_argument("--username", default=os.environ.get("ECB_SURREALDB_USERNAME", "ecb_local"))
    parser.add_argument("--password", default=os.environ.get("ECB_SURREALDB_PASSWORD", ""))
    parser.add_argument(
        "--apply", action="store_true", help="Write to SurrealDB (default: dry-run)."
    )
    parser.add_argument("--report-path", type=Path, default=None)
    args = parser.parse_args()

    target_db = SurrealDatabase(
        SurrealConfig(
            url=args.surreal_url,
            namespace=args.namespace,
            database=args.database,
            username=args.username,
            password=args.password,
        )
    )
    try:
        report = migrate_sqlite_to_surrealdb(args.sqlite_path, target_db, dry_run=not args.apply)
    finally:
        target_db.close()

    payload = json.dumps(report.to_dict(), indent=2)
    if args.report_path:
        args.report_path.parent.mkdir(parents=True, exist_ok=True)
        args.report_path.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    raise SystemExit(0 if report.ok else 1)


if __name__ == "__main__":
    main()
