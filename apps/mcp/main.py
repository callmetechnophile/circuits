"""CLI entrypoint for running the local-first ECB MCP server over stdio or Streamable HTTP."""

from __future__ import annotations

import argparse
import os

from apps.mcp.server import create_mcp_server
from ecb.config import Settings
from ecb.logging import configure_logging
from ecb.security.context import CallerContext
from ecb.services.container import build_container


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local ECB MCP server (SurrealDB).")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="MCP transport mode (default: stdio).",
    )
    parser.add_argument(
        "--surreal-url",
        default=None,
        help="Override ECB_SURREALDB_URL.",
    )
    parser.add_argument(
        "--namespace",
        default=None,
        help="Override ECB_SURREALDB_NAMESPACE.",
    )
    parser.add_argument(
        "--database",
        default=None,
        help="Override ECB_SURREALDB_DATABASE.",
    )
    args = parser.parse_args()

    overrides: dict[str, str] = {}
    if args.surreal_url:
        overrides["surrealdb_url"] = args.surreal_url
    if args.namespace:
        overrides["surrealdb_namespace"] = args.namespace
    if args.database:
        overrides["surrealdb_database"] = args.database
    settings = Settings(**overrides)  # type: ignore[arg-type]
    configure_logging(settings.log_level, json_format=settings.log_json)

    container = build_container(settings)
    is_local_admin = os.environ.get("ECB_LOCAL_ADMIN", "true").lower() in ("1", "true", "yes")

    def _local_caller_factory() -> CallerContext:
        if settings.client_api_key and not settings.client_api_key.startswith("CHANGE_ME"):
            return container.auth.authenticate_api_key(settings.client_api_key, origin="stdio")
        return container.auth.resolve_local_caller(
            settings.local_client_id, is_local_admin=is_local_admin, origin="stdio"
        )

    try:
        mcp = create_mcp_server(container, default_caller_factory=_local_caller_factory)
        mcp.run(transport=args.transport)
    finally:
        container.close()


if __name__ == "__main__":
    main()
