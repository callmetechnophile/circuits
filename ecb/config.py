"""Application configuration loaded from environment variables (local SurrealDB only)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for local-first ECB backed solely by persistent SurrealDB."""

    model_config = SettingsConfigDict(
        env_prefix="ECB_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Local persistent SurrealDB configuration (sole authoritative database)
    surrealdb_url: str = "ws://127.0.0.1:8010/rpc"
    surrealdb_namespace: str = "ecb"
    surrealdb_database: str = "ecb"
    surrealdb_username: str = "ecb_local"
    surrealdb_password: str = ""
    surrealdb_data_dir: str = ".ecb/surreal_data"
    surrealdb_container_name: str = "ecb-surreal-local"
    surrealdb_volume_name: str = "ecb-surreal-local-vol"
    surrealdb_auto_start: bool = False

    # Encrypted backup & Google Drive disaster recovery
    backup_key_file: str = str(Path.home() / ".ecb" / "backup.key")
    backup_key_b64: str = ""
    backup_backend: Literal["local", "gdrive"] = "gdrive"
    backup_local_dir: str = ".ecb/backups"
    backup_gdrive_folder: str = "ECB-Backups"
    backup_gdrive_folder_id: str = ""
    backup_keep_last_n: int = Field(default=7, ge=1)
    backup_keep_daily: int = Field(default=7, ge=0)
    backup_keep_weekly: int = Field(default=4, ge=0)

    log_level: str = "INFO"
    log_json: bool = True

    auth_enabled: bool = True
    local_client_id: str = "local-dev-client"
    client_api_key: str = ""
    request_max_bytes: int = Field(default=1_048_576, ge=1024)
    rate_limit_per_minute: int = Field(default=120, ge=1)

    github_token: str = ""
    github_repo: str = ""
    github_default_branch: str = "main"
    github_allow_push: bool = False
    github_allow_pr: bool = False

    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    allowed_hosts: str = "127.0.0.1,localhost"
    mcp_path: str = "/mcp"
    mcp_stateless_http: bool = True

    # OpenAI Secure MCP Tunnel client helper settings (secrets stay in env outside Git)
    tunnel_client_bin: str = "tunnel-client"
    tunnel_id: str = ""
    tunnel_profile: str = "ecb-local"
    tunnel_health_url: str = "http://127.0.0.1:8090"

    # Optional real public HTTPS base URL (e.g., reverse proxy / Cloudflare Tunnel)
    # Leave blank until actually provisioned; M8 never fabricates placeholder domains.
    public_mcp_base_url: str = ""

    @property
    def allowed_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]

    @property
    def normalized_mcp_path(self) -> str:
        raw = self.mcp_path.strip() or "/mcp"
        return raw if raw.startswith("/") else f"/{raw}"
