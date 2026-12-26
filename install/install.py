#!/usr/bin/env python3
"""OS-aware, stdlib-only CIRCUIT MCP installer, upgrader, uninstaller, and health checker.

Supported clients (schema-native per client):
- antigravity: ~/.gemini/antigravity/mcp_config.json (root key: "mcpServers", includes cwd)
- claude-code: <project>/.mcp.json or ~/.claude.json (root key: "mcpServers", type: "stdio")
- cursor:      ~/.cursor/mcp.json (root key: "mcpServers", ${env:VAR} syntax)
- vscode:      <project>/.vscode/mcp.json (root key: "servers", type: "stdio")

Never overwrites unrelated MCP servers, creates a timestamped backup before every edit,
never embeds plaintext API keys, and asks for consent unless `--yes` is explicitly passed.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import socket
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ENTRY_NAME = "circuit"


def detect_os() -> str:
    name = platform.system().lower()
    if "windows" in name:
        return "windows"
    if "darwin" in name:
        return "macos"
    return "linux"


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _default_python(repo_root: Path) -> str:
    win_venv = repo_root / ".venv" / "Scripts" / "python.exe"
    nix_venv = repo_root / ".venv" / "bin" / "python"
    if win_venv.is_file():
        return str(win_venv)
    if nix_venv.is_file():
        return str(nix_venv)
    return sys.executable


def _client_config_path(
    client: str, *, home: Path, project_dir: Path | None
) -> tuple[Path, str]:
    if client == "antigravity":
        return home / ".gemini" / "antigravity" / "mcp_config.json", "mcpServers"
    if client == "cursor":
        return home / ".cursor" / "mcp.json", "mcpServers"
    if client == "claude-code":
        if project_dir is not None:
            return project_dir / ".mcp.json", "mcpServers"
        return home / ".claude.json", "mcpServers"
    if client == "vscode":
        base = project_dir if project_dir is not None else Path.cwd()
        return base / ".vscode" / "mcp.json", "servers"
    raise ValueError(f"Unsupported client '{client}'.")


def detect_installed_clients(home: Path, project_dir: Path | None = None) -> list[str]:
    found: list[str] = []
    if (home / ".gemini" / "antigravity").exists():
        found.append("antigravity")
    if (home / ".cursor").exists() or shutil.which("cursor"):
        found.append("cursor")
    if (home / ".claude.json").exists() or (home / ".claude").exists() or shutil.which("claude"):
        found.append("claude-code")
    if shutil.which("code") or (project_dir and (project_dir / ".vscode").exists()):
        found.append("vscode")
    return found


def build_client_entry(
    client: str, *, repo_root: Path, python_exe: str, surreal_url: str
) -> dict[str, Any]:
    root_posix = str(repo_root.resolve()).replace("\\", "/")
    base_env: dict[str, str] = {
        "PYTHONPATH": root_posix,
        "ECB_LOCAL_CLIENT_ID": f"{client}-local",
        "ECB_SURREALDB_NAMESPACE": "ecb",
        "ECB_SURREALDB_DATABASE": "ecb",
    }
    if client == "antigravity":
        base_env["ECB_SURREALDB_URL"] = surreal_url
        return {
            "command": python_exe,
            "args": ["-m", "apps.mcp.main", "--transport", "stdio"],
            "cwd": root_posix,
            "env": base_env,
        }
    if client == "claude-code":
        base_env["ECB_SURREALDB_URL"] = surreal_url
        return {
            "type": "stdio",
            "command": python_exe,
            "args": ["-m", "apps.mcp.main", "--transport", "stdio"],
            "env": base_env,
        }
    if client == "cursor":
        base_env["ECB_SURREALDB_URL"] = surreal_url
        return {
            "command": python_exe,
            "args": ["-m", "apps.mcp.main", "--transport", "stdio"],
            "env": base_env,
        }
    if client == "vscode":
        base_env["ECB_SURREALDB_URL"] = surreal_url
        return {
            "type": "stdio",
            "command": python_exe,
            "args": ["-m", "apps.mcp.main", "--transport", "stdio"],
            "env": base_env,
        }
    raise ValueError(f"Unsupported client '{client}'.")


def _backup_file(path: Path) -> Path | None:
    if not path.is_file():
        return None
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    bak = path.with_suffix(f"{path.suffix}.circuit-{ts}.bak")
    shutil.copy2(path, bak)
    return bak


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    raw = path.read_text(encoding="utf-8-sig").strip()
    if not raw:
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}.")
    return data


def _check_tcp(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def run_health_check(home: Path, project_dir: Path | None) -> dict[str, Any]:
    surreal_up = _check_tcp("127.0.0.1", 8010)
    api_up = _check_tcp("127.0.0.1", 8000)
    configured: dict[str, bool] = {}
    for client in ("antigravity", "claude-code", "cursor", "vscode"):
        cfg_path, root_key = _client_config_path(client, home=home, project_dir=project_dir)
        try:
            data = _load_json(cfg_path)
            configured[client] = ENTRY_NAME in data.get(root_key, {})
        except Exception:
            configured[client] = False
    return {
        "os": detect_os(),
        "surrealdb_127_0_0_1_8010": surreal_up,
        "circuit_api_127_0_0_1_8000": api_up,
        "configured_clients": configured,
    }


def apply_action(
    action: str,
    clients: list[str],
    *,
    home: Path,
    project_dir: Path | None,
    repo_root: Path,
    python_exe: str,
    surreal_url: str,
    dry_run: bool,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for client in clients:
        cfg_path, root_key = _client_config_path(client, home=home, project_dir=project_dir)
        data = _load_json(cfg_path)
        section = data.get(root_key)
        if not isinstance(section, dict):
            section = {}

        if action in ("install", "upgrade"):
            entry = build_client_entry(
                client, repo_root=repo_root, python_exe=python_exe, surreal_url=surreal_url
            )
            section[ENTRY_NAME] = entry
            data[root_key] = section
            bak: Path | None = None
            if not dry_run:
                cfg_path.parent.mkdir(parents=True, exist_ok=True)
                bak = _backup_file(cfg_path)
                cfg_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            results.append(
                {
                    "client": client,
                    "action": action,
                    "path": str(cfg_path),
                    "root_key": root_key,
                    "backup": str(bak) if bak else None,
                    "dry_run": dry_run,
                    "ok": True,
                }
            )
        elif action == "uninstall":
            existed = ENTRY_NAME in section
            bak = None
            if existed and not dry_run:
                bak = _backup_file(cfg_path)
                section.pop(ENTRY_NAME, None)
                data[root_key] = section
                cfg_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            results.append(
                {
                    "client": client,
                    "action": "uninstall",
                    "path": str(cfg_path),
                    "removed": existed,
                    "backup": str(bak) if bak else None,
                    "dry_run": dry_run,
                    "ok": True,
                }
            )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="CIRCUIT local MCP client installer.")
    parser.add_argument(
        "action",
        choices=["install", "upgrade", "uninstall", "check"],
        default="install",
        nargs="?",
    )
    parser.add_argument(
        "--clients",
        default="",
        help="Comma-separated clients: antigravity,claude-code,cursor,vscode",
    )
    parser.add_argument("--repo-root", default=str(_default_repo_root()))
    parser.add_argument("--python", dest="python_exe", default="")
    parser.add_argument("--surreal-url", default="ws://127.0.0.1:8010/rpc")
    parser.add_argument("--target-home", default="")
    parser.add_argument("--project-dir", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", action="store_true", help="Skip interactive consent prompt.")
    args = parser.parse_args()

    home = Path(args.target_home).resolve() if args.target_home else Path.home()
    project_dir = Path(args.project_dir).resolve() if args.project_dir else None
    repo_root = Path(args.repo_root).resolve()
    python_exe = args.python_exe or _default_python(repo_root)

    if args.action == "check":
        print(json.dumps(run_health_check(home, project_dir), indent=2))
        return 0

    if args.clients.strip():
        selected = [c.strip() for c in args.clients.split(",") if c.strip()]
    else:
        selected = detect_installed_clients(home, project_dir)
    if not selected:
        print(
            json.dumps(
                {
                    "ok": False,
                    "message": "No compatible clients detected. Pass --clients explicitly.",
                    "supported": ["antigravity", "claude-code", "cursor", "vscode"],
                },
                indent=2,
            )
        )
        return 2

    if not args.yes and not args.dry_run:
        print(f"CIRCUIT installer ({detect_os()}) will {args.action}: {', '.join(selected)}")
        reply = input("Proceed? [y/N]: ").strip().lower()
        if reply not in ("y", "yes"):
            print("Aborted by user.")
            return 1

    entry_file = repo_root / "apps" / "mcp" / "main.py"
    if args.action in ("install", "upgrade") and not entry_file.is_file():
        print(f"Warning: {entry_file} not found.", file=sys.stderr)

    os.environ.setdefault("CIRCUIT_INSTALLER_ACTIVE", "1")
    results = apply_action(
        args.action,
        selected,
        home=home,
        project_dir=project_dir,
        repo_root=repo_root,
        python_exe=python_exe,
        surreal_url=args.surreal_url,
        dry_run=args.dry_run,
    )
    output = {
        "os": detect_os(),
        "action": args.action,
        "results": results,
        "health": run_health_check(home, project_dir),
    }
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
