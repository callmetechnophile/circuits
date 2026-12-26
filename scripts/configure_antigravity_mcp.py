"""CLI helper to preview or safely merge ECB into Antigravity's global MCP config."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ecb.integration.antigravity_config import (
    DEFAULT_CONFIG_PATH,
    build_http_entry,
    build_stdio_entry,
    merge_mcp_config,
)
from ecb.logging import redact_value


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Safely preview or merge ECB into Antigravity mcp_config.json."
    )
    parser.add_argument("--config-path", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--server-name", default="ecb")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--surreal-url", default="ws://127.0.0.1:8010/rpc")
    parser.add_argument("--namespace", default="ecb")
    parser.add_argument("--database", default="ecb")
    parser.add_argument("--python", dest="python_executable", default=None)
    parser.add_argument("--pythonpath", default=None, help="Override PYTHONPATH in env.")
    parser.add_argument(
        "--cwd", default=None, help="Optional cwd field (only if host supports it)."
    )
    parser.add_argument("--client-id", default="antigravity-local")
    parser.add_argument("--server-url", default="http://127.0.0.1:8000/mcp")
    parser.add_argument("--apply", action="store_true", help="Write changes after creating backup.")
    parser.add_argument("--replace-existing", action="store_true")
    args = parser.parse_args()

    if args.transport == "stdio":
        entry = build_stdio_entry(
            surreal_url=args.surreal_url,
            namespace=args.namespace,
            database=args.database,
            python_executable=args.python_executable,
            local_client_id=args.client_id,
            pythonpath=args.pythonpath,
            cwd=args.cwd,
        )
    else:
        entry = build_http_entry(server_url=args.server_url)

    result = merge_mcp_config(
        args.config_path,
        args.server_name,
        entry,
        apply=args.apply,
        replace_existing=args.replace_existing,
    )
    print(json.dumps(redact_value(result), indent=2))


if __name__ == "__main__":
    main()
