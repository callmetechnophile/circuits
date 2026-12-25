"""Application configuration loaded from environment variables."""

from __future__ import annotations

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for ECB nodes (local or cloud)."""

    model_config = SettingsConfigDict(
        env_prefix="ECB_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    node_mode: Literal["local", "cloud"] = "local"
    database_url: str = "sqlite:///./.ecb/ecb_local.db"
    cloud_database_backend: Literal["postgresql", "surrealdb"] = "postgresql"
    cloud_database_url: str = ""
    cloud_api_url: str = "http://127.0.0.1:8000"

    # SurrealDB cloud backend configuration (used when cloud_database_backend == "surrealdb")
    surrealdb_url: str = ""
    surrealdb_namespace: str = "ecb"
    surrealdb_database: str = "ecb"
    surrealdb_username: str = ""
    surrealdb_password: str = ""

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

    @property
    def is_surrealdb(self) -> bool:
        return self.node_mode == "cloud" and self.cloud_database_backend == "surrealdb"

    @property
    def is_sqlite(self) -> bool:
        return not self.is_surrealdb and self.database_url.startswith("sqlite")

    @property
    def is_postgres(self) -> bool:
        return not self.is_surrealdb and self.database_url.startswith(("postgresql", "postgres"))

    @property
    def allowed_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]
