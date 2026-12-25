"""CLI utility for repeatable, read-only-source PostgreSQL -> SurrealDB migration."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from adapters.persistence.database import create_ecb_engine
from adapters.surrealdb import SurrealConfig, SurrealDatabase
from adapters.surrealdb.migrator import migrate_sqlalchemy_to_surrealdb


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Migrate ECB data from PostgreSQL (read-only) to SurrealDB."
    )
    parser.add_argument(
        "--source-url",
        default=os.environ.get("ECB_DATABASE_URL", ""),
        help="Source SQLAlchemy/PostgreSQL URL (never modified).",
    )
    parser.add_argument(
        "--surreal-url",
        default=os.environ.get("ECB_SURREALDB_URL", ""),
    )
    parser.add_argument("--namespace", default=os.environ.get("ECB_SURREALDB_NAMESPACE", "ecb"))
    parser.add_argument("--database", default=os.environ.get("ECB_SURREALDB_DATABASE", "ecb"))
    parser.add_argument("--username", default=os.environ.get("ECB_SURREALDB_USERNAME", ""))
    parser.add_argument("--password", default=os.environ.get("ECB_SURREALDB_PASSWORD", ""))
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute migration writes. Default is --dry-run.",
    )
    parser.add_argument("--report-path", type=Path, default=None)
    args = parser.parse_args()

    if not args.source_url:
        raise SystemExit("ERROR: Provide --source-url or ECB_DATABASE_URL.")
    if not args.apply and not args.surreal_url:
        args.surreal_url = "ws://127.0.0.1:8000/rpc"

    src_engine = create_ecb_engine(args.source_url)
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
        report = migrate_sqlalchemy_to_surrealdb(src_engine, target_db, dry_run=not args.apply)
    finally:
        target_db.close()
        src_engine.dispose()

    payload = json.dumps(report.to_dict(), indent=2)
    if args.report_path:
        args.report_path.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    raise SystemExit(0 if report.ok else 1)


if __name__ == "__main__":
    main()
