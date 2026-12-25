"""Safe, non-destructive Antigravity global MCP configuration generator and merger.

Verified schema from Antigravity docs (`agy-customizations/docs/mcp_servers.md`):
- Global config location: `~/.gemini/config/mcp_config.json`
- Top-level object with key `"mcpServers"` mapping server name -> config object.
- Local stdio server entry uses `"command"`, `"args"`, and optional `"env"`
  (`cwd` is not part of the documented Antigravity stdio schema, so `PYTHONPATH`
  is set inside `"env"` to guarantee imports work from any working directory).
- Remote Streamable HTTP server entry uses `"url"` (legacy `"serverUrl"` also accepted)
  and optional `"headers"`.
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = Path.home() / ".gemini" / "config" / "mcp_config.json"


class ConfigMergeError(ValueError):
    """Raised when an existing MCP config file cannot be safely merged."""


def build_stdio_entry(
    *,
    surreal_url: str = "ws://127.0.0.1:8010/rpc",
    namespace: str = "ecb",
    database: str = "ecb",
    python_executable: str | None = None,
    local_client_id: str = "antigravity-local",
    pythonpath: str | Path | None = None,
    cwd: str | Path | None = None,
) -> dict[str, Any]:
    """Build an Antigravity MCP config entry for local stdio transport backed by SurrealDB.

    Includes `PYTHONPATH` in `env` so `python -m apps.mcp.main` imports cleanly
    regardless of the host process working directory. Only adds `cwd` when
    explicitly requested by the caller.
    """
    exe = python_executable or sys.executable
    resolved_pythonpath = (
        Path(pythonpath).resolve().as_posix() if pythonpath else REPO_ROOT.as_posix()
    )
    entry: dict[str, Any] = {
        "command": exe,
        "args": [
            "-m",
            "apps.mcp.main",
            "--transport",
            "stdio",
            "--surreal-url",
            surreal_url,
            "--namespace",
            namespace,
            "--database",
            database,
        ],
        "env": {
            "ECB_LOCAL_CLIENT_ID": local_client_id,
            "PYTHONPATH": resolved_pythonpath,
        },
    }
    if cwd is not None:
        entry["cwd"] = Path(cwd).resolve().as_posix()
    return entry


def build_http_entry(
    *,
    server_url: str,
    api_key_placeholder: str = "Bearer CHANGE_ME_ECB_CLIENT_API_KEY",
) -> dict[str, Any]:
    """Build an Antigravity MCP config entry for remote Streamable HTTP transport."""
    return {
        "url": server_url,
        "headers": {
            "Authorization": api_key_placeholder,
        },
    }


def merge_mcp_config(
    config_path: Path,
    server_name: str,
    entry: dict[str, Any],
    *,
    apply: bool = False,
    replace_existing: bool = False,
) -> dict[str, Any]:
    """Safely merge `server_name` into an Antigravity `mcp_config.json`.

    - Never modifies the file unless `apply=True`.
    - Creates a timestamped backup copy when modifying an existing file.
    - Preserves all unrelated entries under `mcpServers`.
    - Refuses to overwrite an existing `server_name` entry unless `replace_existing=True`.
    """
    existing_data: dict[str, Any] = {}
    backup_path: Path | None = None
    existed = config_path.exists()

    if existed:
        raw = config_path.read_text(encoding="utf-8")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ConfigMergeError(
                f"Existing config '{config_path}' is invalid JSON; refusing to overwrite."
            ) from exc
        if not isinstance(parsed, dict):
            raise ConfigMergeError(
                f"Existing config '{config_path}' must be a JSON object; refusing to overwrite."
            )
        existing_data = parsed

    servers = existing_data.get("mcpServers")
    if servers is None:
        servers = {}
    if not isinstance(servers, dict):
        raise ConfigMergeError(
            f"Existing config '{config_path}' has non-object 'mcpServers'; refusing to overwrite."
        )

    if server_name in servers and not replace_existing:
        raise ConfigMergeError(
            f"Server entry '{server_name}' already exists in '{config_path}'. "
            "Pass replace_existing=True to update it."
        )

    merged = dict(existing_data)
    new_servers = dict(servers)
    new_servers[server_name] = entry
    merged["mcpServers"] = new_servers

    if apply:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        if existed:
            ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            backup_path = config_path.with_name(f"{config_path.name}.bak.{ts}")
            shutil.copy2(config_path, backup_path)
        tmp_path = config_path.with_name(f"{config_path.name}.tmp")
        tmp_path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
        tmp_path.replace(config_path)

    return {
        "config_path": str(config_path),
        "applied": apply,
        "backup_path": str(backup_path) if backup_path else None,
        "server_name": server_name,
        "preserved_servers": sorted(k for k in servers if k != server_name),
        "merged_config": merged,
    }
