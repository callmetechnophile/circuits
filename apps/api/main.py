"""Uvicorn entrypoint for running the ECB HTTP API and remote Streamable HTTP MCP endpoint."""

from __future__ import annotations

import uvicorn

from apps.api.app import create_app
from ecb.config import Settings
from ecb.logging import configure_logging


def main() -> None:
    settings = Settings()
    configure_logging(settings.log_level, json_format=settings.log_json)
    app = create_app(settings)
    uvicorn.run(app, host=settings.api_host, port=settings.api_port)


if __name__ == "__main__":
    main()
