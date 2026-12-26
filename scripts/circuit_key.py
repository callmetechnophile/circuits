#!/usr/bin/env python3
"""Issue a scoped least-privilege CIRCUIT API key for any web AI platform and copy to clipboard.

Never prints the plaintext key to stdout unless `--show` is explicitly supplied.
Stores key metadata strictly in local SurrealDB (SHA-256 hashed) and creates an M8
connection profile so every client has its own auditable, revocable identity.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from ecb.config import Settings
from ecb.domain.enums import Role
from ecb.m8.models import ConnectionProfileCreate
from ecb.security.context import CallerContext
from ecb.services.container import build_container


def _copy_to_clipboard(text: str) -> bool:
    for cmd in (["clip.exe"], ["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"]):
        if shutil.which(cmd[0]):
            res = subprocess.run(cmd, input=text.encode("utf-8"), check=False)
            if res.returncode == 0:
                return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Issue a scoped CIRCUIT API key for a web agent.")
    parser.add_argument(
        "platform",
        choices=[
            "chatgpt-web",
            "claude-web",
            "gemini-enterprise",
            "perplexity-web",
            "meta-muse",
            "generic-http",
        ],
    )
    parser.add_argument("--project-id", action="append", default=[], help="Target project UUID.")
    parser.add_argument(
        "--role", choices=["reader", "agent", "maintainer"], default="agent"
    )
    parser.add_argument("--label", default="")
    parser.add_argument("--creds-file", default=".ecb/local_surreal.json")
    parser.add_argument("--show", action="store_true", help="Print key to stdout (use carefully).")
    args = parser.parse_args()

    creds_path = Path(args.creds_file)
    if not creds_path.is_file():
        print(f"Error: {creds_path} not found. Set ECB_SURREALDB_* env vars.", file=sys.stderr)
        return 2
    creds = json.loads(creds_path.read_text(encoding="utf-8-sig"))
    settings = Settings(
        surrealdb_url=str(creds.get("url") or "ws://127.0.0.1:8010/rpc"),
        surrealdb_namespace=str(creds.get("namespace") or "ecb"),
        surrealdb_database=str(creds.get("database") or "ecb"),
        surrealdb_username=str(creds["username"]),
        surrealdb_password=str(creds["password"]),
    )
    svc = build_container(settings)
    try:
        admin = CallerContext(
            client_id="circuit-key-cli",
            origin="local",
            roles=frozenset({Role.ADMIN}),
            is_admin=True,
        )
        project_ids = list(args.project_id)
        if not project_ids:
            active = [p for p in svc.projects.list_projects(admin) if not p.is_archived]
            project_ids = [p.id for p in active]
        label = args.label or f"{args.platform} Connector"
        prof, raw_key, _ = svc.connections.create_profile(
            admin,
            ConnectionProfileCreate(
                platform_id=args.platform,
                label=label,
                project_ids=project_ids,
                role=Role(args.role),
            ),
        )
        copied = _copy_to_clipboard(raw_key)
        print(
            json.dumps(
                {
                    "profile_id": prof.id,
                    "client_id": prof.client_id,
                    "key_prefix": prof.key_prefix,
                    "platform": args.platform,
                    "role": args.role,
                    "project_ids": project_ids,
                    "copied_to_clipboard": copied,
                },
                indent=2,
            )
        )
        if args.show:
            print(raw_key)
        elif not copied:
            print("Note: clipboard tool unavailable; re-run with --show to display key.")
        return 0
    finally:
        svc.close()


if __name__ == "__main__":
    raise SystemExit(main())
